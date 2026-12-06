"""Persisted retries, recovery and private retention with a fake reviewer."""

import hashlib
import json
from datetime import timedelta
from uuid import uuid4

import anyio
import pytest
from sqlmodel import Session, select

from replay_jam.config import Settings
from replay_jam.database import make_engine
from replay_jam.jobs import expire_recordings, recover_jobs, run_one_job
from replay_jam.models import Chunk, Finding, Recording, ReviewJob, utcnow
from replay_jam.storage import clean_interrupted_files, erase_recording, put_chunk, recording_dir


@pytest.fixture
def anyio_backend():
    return "asyncio"


@pytest.fixture
def queue(tmp_path):
    settings = Settings(
        data_dir=tmp_path / "private",
        admin_token="test-admin-secret",
        seed_demo=False,
        worker_enabled=False,
        retry_delay_seconds=0,
    )
    engine = make_engine(settings)
    sid = str(uuid4())
    envelope = {
        "version": 1,
        "meta": {"seq": 0},
        "events": [
            {
                "type": 2,
                "timestamp": 1_800_000_000_000,
                "data": {"node": {"type": 0, "id": 1, "childNodes": []}},
            }
        ],
    }
    raw = json.dumps(envelope).encode()
    with Session(engine) as db:
        db.add(Recording(id=sid, status="queued"))
        job = ReviewJob(session_id=sid)
        db.add(job)
        db.add(
            Chunk(
                session_id=sid,
                seq=0,
                sha256=hashlib.sha256(raw).hexdigest(),
                size=len(raw),
                path=put_chunk(settings, sid, 0, raw),
            )
        )
        db.commit()
        job_id = job.id
    yield engine, settings, sid, job_id
    engine.dispose()


async def successful_review(envelopes, config):
    assert envelopes and config.work_dir.is_relative_to(config.work_dir.parents[3])
    return {
        "report": {
            "summary": "The user completed a step.",
            "outcome": "completed",
            "journey": [],
            "confidence": "high",
            "confidence_reason": "Visible in the synthetic recording.",
            "coverage": {"frames_shown": 1, "limits": []},
            "model": "fake-test-model",
            "cost_usd": 0.01,
            "duration_ms": 10,
            "is_demo": False,
        },
        "findings": [
            {
                "kind": "dead_click",
                "severity": "slows_task",
                "title": "Test finding",
                "what_happened": "A synthetic event had no visible result.",
                "t_start_ms": 0,
                "t_end_ms": 1,
                "route": "/",
                "evidence": [{"type": "event", "ref": "0", "note": "Synthetic test evidence."}],
                "repro_steps": [],
                "suggested_issue": None,
            }
        ],
        "timeline": [{"t_ms": 0, "kind": "page", "text": "Synthetic page"}],
    }


@pytest.mark.anyio
async def test_job_persists_completion_and_findings(queue):
    engine, settings, sid, job_id = queue
    assert await run_one_job(engine, settings, successful_review)
    with Session(engine) as db:
        job = db.get(ReviewJob, job_id)
        recording = db.get(Recording, sid)
        assert job.status == "completed" and job.attempts == 1
        assert job.completed_at and job.cost_usd == 0.01
        assert recording.status == "reviewed"
        assert recording.report["model"] == "fake-test-model"
        assert len(db.exec(select(Finding).where(Finding.session_id == sid)).all()) == 1
    assert not await run_one_job(engine, settings, successful_review)


@pytest.mark.anyio
async def test_transient_failure_retries_without_losing_state(queue):
    engine, settings, sid, job_id = queue

    async def broken(_envelopes, _config):
        raise RuntimeError("Provider temporarily unavailable")

    assert await run_one_job(engine, settings, broken)
    with Session(engine) as db:
        job = db.get(ReviewJob, job_id)
        assert job.status == "queued" and job.attempts == 1
        assert "retry" in job.stage
        assert db.get(Recording, sid).error
    assert await run_one_job(engine, settings, successful_review)
    with Session(engine) as db:
        job = db.get(ReviewJob, job_id)
        assert job.status == "completed" and job.attempts == 2
        assert job.error is None
        assert db.get(Recording, sid).error is None


@pytest.mark.anyio
async def test_retry_limit_and_secret_redaction(queue, monkeypatch):
    engine, settings, sid, job_id = queue
    monkeypatch.setenv("GOOGLE_API_KEY", "sensitive-provider-key")

    async def broken(_envelopes, _config):
        raise RuntimeError(f"sensitive-provider-key {settings.admin_token}")

    for _ in range(settings.review_max_attempts):
        assert await run_one_job(engine, settings, broken)
    assert not await run_one_job(engine, settings, broken)
    with Session(engine) as db:
        job = db.get(ReviewJob, job_id)
        assert job.status == "failed" and job.attempts == 3
        assert "sensitive-provider-key" not in job.error
        assert settings.admin_token not in job.error
        assert "[redacted]" in job.error
        assert db.get(Recording, sid).status == "failed"


@pytest.mark.anyio
async def test_process_interruption_is_recovered_after_restart(queue):
    engine, settings, sid, job_id = queue

    async def interrupted(_envelopes, _config):
        await anyio.sleep_forever()

    with anyio.move_on_after(0.05):
        await run_one_job(engine, settings, interrupted)
    with Session(engine) as db:
        job = db.get(ReviewJob, job_id)
        assert job.status == "running" and job.attempts == 1
    engine.dispose()
    reopened = make_engine(settings)
    assert recover_jobs(reopened, settings) == 1
    assert await run_one_job(reopened, settings, successful_review)
    with Session(reopened) as db:
        job = db.get(ReviewJob, job_id)
        assert job.status == "completed" and job.attempts == 2
        assert db.get(Recording, sid).status == "reviewed"
    reopened.dispose()


def test_final_interrupted_attempt_stays_visible_as_failed(queue):
    engine, settings, sid, job_id = queue
    with Session(engine) as db:
        job = db.get(ReviewJob, job_id)
        job.status = "running"
        job.attempts = settings.review_max_attempts
        db.add(job)
        db.commit()
    assert recover_jobs(engine, settings) == 1
    with Session(engine) as db:
        assert db.get(ReviewJob, job_id).status == "failed"
        assert db.get(Recording, sid).status == "failed"


@pytest.mark.anyio
async def test_delete_while_reviewing_never_resurrects_session(queue):
    engine, settings, sid, job_id = queue

    async def deleting(envelopes, config):
        with Session(engine) as db:
            erase_recording(db, settings, db.get(Recording, sid))
            db.commit()
        return await successful_review(envelopes, config)

    assert await run_one_job(engine, settings, deleting)
    with Session(engine) as db:
        assert db.get(Recording, sid) is None
        assert db.get(ReviewJob, job_id) is None
        assert not db.exec(select(Finding)).all()
    assert not recording_dir(settings, sid).exists()


def test_retention_erases_files_and_related_rows_keeps_demo(queue):
    engine, settings, sid, job_id = queue
    demo_id = str(uuid4())
    with Session(engine) as db:
        recording = db.get(Recording, sid)
        recording.status = "failed"
        recording.received_at = utcnow() - timedelta(days=31)
        db.add(recording)
        db.add(Recording(id=demo_id, is_demo=True, received_at=utcnow() - timedelta(days=100)))
        db.commit()
    assert recording_dir(settings, sid).exists()
    assert expire_recordings(engine, settings) == 1
    assert not recording_dir(settings, sid).exists()
    with Session(engine) as db:
        assert db.get(Recording, sid) is None
        assert db.get(ReviewJob, job_id) is None
        assert not db.exec(select(Chunk)).all()
        assert db.get(Recording, demo_id) is not None


def test_startup_cleans_uncommitted_chunks_and_scratch_files(queue):
    engine, settings, sid, _job_id = queue
    orphan = str(uuid4())
    put_chunk(settings, orphan, 0, b"uncommitted first chunk")
    put_chunk(settings, sid, 5, b"uncommitted later chunk")
    scratch = recording_dir(settings, sid) / "work" / "interrupted"
    scratch.mkdir(parents=True)
    (scratch / "frame.png").write_bytes(b"private rendered pixels")
    clean_interrupted_files(engine, settings)
    assert not recording_dir(settings, orphan).exists()
    assert not (recording_dir(settings, sid) / "chunks" / "000005.json").exists()
    assert (recording_dir(settings, sid) / "chunks" / "000000.json").exists()
    assert not scratch.exists()
