"""Persisted, bounded review jobs. One worker per SQLite installation."""

import os
import shutil
from collections.abc import Awaitable, Callable
from datetime import timedelta
from typing import Any

import anyio
from sqlmodel import Session, col, select

from replay_jam.config import Settings
from replay_jam.models import Finding, Project, Recording, ReviewJob, utcnow
from replay_jam.storage import erase_recording, load_envelopes, recording_dir

Reviewer = Callable[[list[dict[str, Any]], Any], Awaitable[dict[str, Any]]]


def safe_error(exc: Exception, settings: Settings) -> str:
    result = f"{type(exc).__name__}: {exc}"
    secrets = [
        settings.admin_token,
        *(value for key, value in os.environ.items() if key.endswith(("_API_KEY", "_TOKEN", "_SECRET"))),
    ]
    for secret in secrets:
        if secret and len(secret) >= 5:
            result = result.replace(secret, "[redacted]")
    return result[:1000]


def recover_jobs(engine, settings: Settings) -> int:
    count = 0
    with Session(engine) as db:
        for job in db.exec(select(ReviewJob).where(ReviewJob.status == "running")).all():
            recording = db.get(Recording, job.session_id)
            if recording is None:
                db.delete(job)
                continue
            if job.attempts >= settings.review_max_attempts:
                job.status = "failed"
                job.stage = "Review interrupted"
                job.error = "The worker stopped during the final review attempt. You can try again."
                job.completed_at = utcnow()
                recording.status = "failed"
                recording.error = job.error
            else:
                job.status = "queued"
                job.stage = "Resuming interrupted review"
                job.available_at = utcnow()
                recording.status = "queued"
            db.add(job)
            db.add(recording)
            count += 1
        db.commit()
    return count


def expire_recordings(engine, settings: Settings) -> int:
    count = 0
    with Session(engine) as db:
        project = db.get(Project, "default")
        if project is None:
            return 0
        cutoff = utcnow() - timedelta(days=project.retention_days)
        rows = db.exec(
            select(Recording).where(~col(Recording.is_demo), Recording.received_at < cutoff)
        ).all()
        for recording in rows:
            if recording.status in {"queued", "reviewing"}:
                continue
            erase_recording(db, settings, recording)
            count += 1
        db.commit()
    return count


async def run_one_job(engine, settings: Settings, reviewer: Reviewer | None = None) -> bool:
    with Session(engine) as db:
        job = db.exec(
            select(ReviewJob)
            .where(ReviewJob.status == "queued", ReviewJob.available_at <= utcnow())
            .order_by(ReviewJob.created_at)
        ).first()
        if job is None:
            return False
        recording = db.get(Recording, job.session_id)
        if recording is None:
            db.delete(job)
            db.commit()
            return True
        job_id, session_id = job.id, job.session_id
        job.status = "running"
        job.attempts += 1
        job.stage = "Rendering and reviewing session"
        job.error = None
        recording.status = "reviewing"
        recording.error = None
        db.add(job)
        db.add(recording)
        db.commit()
    work_dir = recording_dir(settings, session_id) / "work" / job_id
    try:
        from replay_jam.review import ReviewConfig, review_session

        with Session(engine) as db:
            envelopes = load_envelopes(db, settings, session_id)
        config = ReviewConfig(
            model=settings.model,
            renderer_dir=settings.renderer_dir.resolve(),
            work_dir=work_dir,
            timeout_seconds=settings.review_timeout_seconds,
            asset_origins=[],
        )
        with anyio.fail_after(settings.review_timeout_seconds + 15):
            result = await (reviewer or review_session)(envelopes, config)
        with Session(engine) as db:
            job = db.get(ReviewJob, job_id)
            recording = db.get(Recording, session_id)
            # Deletion during a review must not resurrect the recording.
            if job is None or recording is None:
                return True
            for finding in db.exec(select(Finding).where(Finding.session_id == session_id)).all():
                db.delete(finding)
            for item in result["findings"]:
                values = {
                    key: value
                    for key, value in item.items()
                    if key in Finding.model_fields and key not in {"id", "session_id"}
                }
                db.add(Finding(session_id=session_id, **values))
            report = dict(result["report"])
            report["is_demo"] = False
            recording.report = report
            recording.timeline = result["timeline"]
            recording.status = "reviewed"
            recording.error = None
            job.status = "completed"
            job.stage = "Review complete"
            job.completed_at = utcnow()
            job.cost_usd = report.get("cost_usd")
            db.add(recording)
            db.add(job)
            db.commit()
    except Exception as exc:
        with Session(engine) as db:
            job = db.get(ReviewJob, job_id)
            recording = db.get(Recording, session_id)
            if job is None or recording is None:
                return True
            job.error = safe_error(exc, settings)
            recording.error = job.error
            if job.attempts < settings.review_max_attempts:
                job.status = "queued"
                job.stage = "Review failed, retry scheduled"
                job.available_at = utcnow() + timedelta(
                    seconds=settings.retry_delay_seconds * (2 ** (job.attempts - 1))
                )
                recording.status = "queued"
            else:
                job.status = "failed"
                job.stage = "Review failed"
                job.completed_at = utcnow()
                recording.status = "failed"
            db.add(job)
            db.add(recording)
            db.commit()
    finally:
        shutil.rmtree(work_dir, ignore_errors=True)
    return True


async def worker_loop(engine, settings: Settings, reviewer: Reviewer | None = None) -> None:
    recover_jobs(engine, settings)
    next_retention = 0.0
    while True:
        if anyio.current_time() >= next_retention:
            expire_recordings(engine, settings)
            next_retention = anyio.current_time() + 60
        await run_one_job(engine, settings, reviewer)
        await anyio.sleep(settings.worker_poll_seconds)
