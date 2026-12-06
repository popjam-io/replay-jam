"""Deterministic harness/security tests. Stubbed outputs do not measure agent quality."""

import copy
import json
from pathlib import Path
from types import SimpleNamespace

import anyio
import pytest
from pydantic import ValidationError
from pydantic_ai import BinaryContent, ModelRetry

from replay_jam.review import (
    ReplayFormatError,
    ReviewConfig,
    build_timeline,
    engine,
    load_replay,
    review_session,
)
from replay_jam.review.engine import ReviewDeps, ReviewOutput, validate_findings
from replay_jam.review.events import timeline_for
from replay_jam.review.keyframes import plan_keyframes
from replay_jam.review.models import Finding, RenderedFrame
from replay_jam.review.sight import SightReport, check_sight
from replay_jam.review.timeline import render_text

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture
def anyio_backend():
    return "asyncio"


@pytest.fixture
def fixture():
    return json.loads((ROOT / "fixtures/save_500_silent.json").read_text())


def minimal_envelope(seq=0, start=1000):
    return {
        "version": 1,
        "meta": {"seq": seq},
        "events": [
            {
                "type": 4,
                "timestamp": start,
                "data": {"href": "https://example.test/", "width": 800, "height": 600},
            },
            {"type": 2, "timestamp": start + 1, "data": {"node": {"type": 0, "id": 1, "childNodes": []}}},
            {
                "type": 5,
                "timestamp": start + 500,
                "data": {"tag": "logfire.error", "payload": {"message": "Demo error"}},
            },
        ],
    }


def test_missing_chunk_drops_dependent_events_and_keeps_origin():
    first = minimal_envelope()
    lost_dependency = {"type": 3, "timestamp": 2600, "data": {"source": 3, "id": 3, "x": 0, "y": 30}}
    recovered = minimal_envelope(2, 3000)
    recovered["events"].insert(0, lost_dependency)
    result = load_replay([recovered, first])
    assert result["origin_ms"] == 1000
    assert lost_dependency not in result["events"]
    assert result["gaps"] == [{"after_seq": 0, "before_seq": 2, "from_ms": 500, "to_ms": 2000}]


def test_identical_retries_are_collapsed_but_conflicts_rejected():
    first = minimal_envelope()
    assert len(load_replay([first, copy.deepcopy(first)])["events"]) == 3
    conflict = copy.deepcopy(first)
    conflict["events"][-1]["data"]["payload"]["message"] = "Different"
    with pytest.raises(ReplayFormatError, match="Conflicting"):
        load_replay([first, conflict])


@pytest.mark.parametrize(
    "mutation",
    [
        lambda x: x.update(version=2),
        lambda x: x["meta"].update(seq=-1),
        lambda x: x["meta"].update(seq=1_000_000_000),
        lambda x: x["events"][0]["data"].update(width=100_000),
        lambda x: x["events"][-1].update(timestamp=0),
        lambda x: x["events"][-1].update(type=99),
        lambda x: x["events"][-1].update(type=3, data={"source": 99}),
        lambda x: x["events"][-1].update(type=3, data={"source": 0, "adds": "invalid"}),
        lambda x: x["events"][1]["data"]["node"].update(childNodes=[{"id": 1, "type": 2}]),
    ],
)
def test_invalid_or_unsupported_recordings_fail_closed(mutation):
    envelope = minimal_envelope()
    mutation(envelope)
    with pytest.raises(ReplayFormatError):
        load_replay([envelope])


def test_timeline_uses_actual_failed_request_times(fixture):
    rows = build_timeline(fixture["envelopes"])
    assert any(row["t_ms"] == 8137 and "500" in row["text"] for row in rows)
    assert not any("distinctId" in row["text"] for row in rows)
    # Exact event IDs must be visible to the model, not rounded display times.
    assert "[8137 ms]" in render_text(timeline_for(fixture["envelopes"]))


def test_mutations_cannot_reparent_an_ancestor_into_its_descendant():
    envelope = minimal_envelope()
    envelope["events"][1]["data"]["node"]["childNodes"] = [{"type": 2, "id": 2, "tagName": "html"}]
    envelope["events"].append(
        {
            "type": 3,
            "timestamp": 1700,
            "data": {"source": 0, "adds": [{"parentId": 2, "node": {"id": 1, "type": 0, "childNodes": []}}]},
        }
    )
    with pytest.raises(ReplayFormatError, match="ancestry"):
        load_replay([envelope])


def test_initial_missing_chunks_are_reported_with_recording_origin():
    result = load_replay([minimal_envelope(2)])
    assert result["origin_ms"] == 1000
    assert result["gaps"] == [{"after_seq": None, "before_seq": 2, "from_ms": 0, "to_ms": 0}]


def test_sight_needs_checkable_images_and_correct_codes():
    assert not check_sight(shown_frame_codes=[], shown_clip_codes=[], probes=[], reported=SightReport()).ok
    assert not check_sight(
        shown_frame_codes=[("AC37", 500)], shown_clip_codes=[], probes=[], reported=SightReport()
    ).ok
    assert check_sight(
        shown_frame_codes=[("AC37", 500)],
        shown_clip_codes=[],
        probes=[],
        reported=SightReport(frame_codes=[{"code": "AC37", "t_ms": 500}]),
    ).ok


def output_with(finding):
    return ReviewOutput(
        summary="Test result",
        outcome="blocked",
        journey=[],
        findings=[finding],
        sight=SightReport(),
        confidence="medium",
        confidence_reason="Stub",
    )


def test_provider_schema_simplification_keeps_local_output_limits():
    schema = json.dumps(ReviewOutput.model_json_schema())
    assert "maxLength" not in schema and "maxItems" not in schema
    assert "enum" in schema and "required" in schema
    with pytest.raises(ValidationError):
        ReviewOutput(
            summary="x" * 4001,
            outcome="unknown",
            journey=[],
            findings=[],
            sight=SightReport(),
            confidence="low",
            confidence_reason="test",
        )


def test_findings_cannot_cite_invented_or_unseen_evidence(fixture, tmp_path):
    timeline = timeline_for(fixture["envelopes"])
    finding = Finding.model_validate(fixture["findings"][0])
    deps = ReviewDeps(
        timeline,
        [],
        [RenderedFrame(id="8733", t_ms=8733, file="frame.png", width=800, height=600)],
        tmp_path,
        [],
        {"8733"},
    )
    validate_findings(output_with(finding), deps)
    finding.evidence[0].ref = "8138"
    with pytest.raises(ModelRetry, match="was not supplied"):
        validate_findings(output_with(finding), deps)
    finding.evidence[0].ref = "8137"
    deps.shown.clear()
    with pytest.raises(ModelRetry, match="was not supplied"):
        validate_findings(output_with(finding), deps)


@pytest.mark.anyio
async def test_real_renderer_writes_captioned_frames(fixture, tmp_path):
    config = ReviewConfig("test", ROOT / "renderer", tmp_path)
    timeline = timeline_for(fixture["envelopes"])
    plans = plan_keyframes(timeline, max_frames=4)
    plans[0].code = "AC37"
    manifest = await engine.render_frames(fixture["envelopes"], config, tmp_path, plans, timeline.origin_ms)
    assert len(manifest.frames) == len(plans)
    assert manifest.frames[0].code == "AC37"
    assert "allow-scripts" not in manifest.sandbox_tokens
    assert "allow-same-origin" in manifest.sandbox_tokens
    for frame in manifest.frames:
        assert (tmp_path / frame.file).read_bytes().startswith(b"\x89PNG")


@pytest.mark.anyio
async def test_renderer_does_not_inherit_model_or_admin_credentials(fixture, tmp_path, monkeypatch):
    monkeypatch.setenv("GOOGLE_API_KEY", "test-provider-credential")
    monkeypatch.setenv("REPLAY_JAM_ADMIN_TOKEN", "test-admin-credential")
    observed = {}

    async def process(*args, **kwargs):
        observed.update(kwargs["env"])
        return SimpleNamespace(returncode=1)

    monkeypatch.setattr(engine.anyio, "run_process", process)
    timeline = timeline_for(fixture["envelopes"])
    with pytest.raises(engine.ReviewError):
        await engine.render_frames(
            fixture["envelopes"],
            ReviewConfig("test", ROOT / "renderer", tmp_path),
            tmp_path,
            plan_keyframes(timeline, max_frames=2),
            timeline.origin_ms,
        )
    assert "GOOGLE_API_KEY" not in observed
    assert "REPLAY_JAM_ADMIN_TOKEN" not in observed
    assert "PATH" in observed


@pytest.mark.anyio
async def test_real_renderer_blocks_recorded_external_images(fixture, tmp_path):
    altered = copy.deepcopy(fixture["envelopes"])
    snapshot = next(
        event["data"]["node"] for chunk in altered for event in chunk["events"] if event["type"] == 2
    )
    pending = [snapshot]
    body = None
    while pending:
        node = pending.pop()
        if node.get("tagName") == "body":
            body = node
            break
        pending.extend(node.get("childNodes", []))
    assert body is not None
    body["childNodes"].append(
        {
            "id": 99001,
            "type": 2,
            "tagName": "img",
            "childNodes": [],
            "attributes": {
                "src": "https://127.0.0.1/private-test.png",
                "onerror": "top.location='https://example.com'",
            },
        }
    )
    timeline = timeline_for(altered)
    manifest = await engine.render_frames(
        altered,
        ReviewConfig("test", ROOT / "renderer", tmp_path),
        tmp_path,
        plan_keyframes(timeline, max_frames=2),
        timeline.origin_ms,
    )
    assert manifest.frames
    assert manifest.blocked_requests >= 1
    assert "allow-scripts" not in manifest.sandbox_tokens


@pytest.mark.anyio
@pytest.mark.parametrize("sight_ok", [True, False])
async def test_review_harness_sends_images_and_cleans_up_with_stub(fixture, tmp_path, monkeypatch, sight_ok):
    observed = {}
    original_render = engine.render_frames

    async def record_render(envelopes, config, directory, plans, origin_ms):
        manifest = await original_render(envelopes, config, directory, plans, origin_ms)
        observed["manifest"] = manifest
        return manifest

    class StubAgent:
        async def run(self, prompt, deps, usage_limits):
            assert any(isinstance(part, BinaryContent) for part in prompt)
            assert usage_limits.request_limit == 8
            manifest = observed["manifest"]
            # This intentionally uses harness internals. It verifies plumbing,
            # not model eyesight or defect detection accuracy.
            sight = SightReport(
                frame_codes=[
                    {"code": frame.code, "t_ms": frame.t_ms} for frame in manifest.frames if frame.code
                ],
                dom_probes=[{"id": probe.id, "answer": probe.expected} for probe in deps.probes],
            )
            if not sight_ok:
                sight.frame_codes = []
            output = ReviewOutput(
                summary="Stubbed harness result",
                outcome="unknown",
                journey=[],
                findings=[],
                sight=sight,
                confidence="low",
                confidence_reason="Test stub",
            )
            return SimpleNamespace(output=output, all_messages=lambda: [])

    monkeypatch.setattr(engine, "render_frames", record_render)
    monkeypatch.setattr(engine, "make_agent", lambda _: StubAgent())
    config = ReviewConfig("test", ROOT / "renderer", tmp_path, max_frames=4)
    if sight_ok:
        result = await review_session(fixture["envelopes"], config)
        assert result["report"]["coverage"]["sight"]["ok"]
        assert result["report"]["cost_usd"] is None
        assert result["report"]["is_demo"] is False
    else:
        with pytest.raises(engine.SightCheckError):
            await review_session(fixture["envelopes"], config)
    assert not list(tmp_path.iterdir())


@pytest.mark.anyio
async def test_review_timeout_is_visible_and_cleans_up(fixture, tmp_path, monkeypatch):
    async def slow(*args):
        await anyio.sleep(10)

    monkeypatch.setattr(engine, "_review", slow)
    with pytest.raises(engine.ReviewError, match="timed out"):
        await review_session(
            fixture["envelopes"], ReviewConfig("test", ROOT / "renderer", tmp_path, timeout_seconds=1)
        )
    assert not list(tmp_path.iterdir())
