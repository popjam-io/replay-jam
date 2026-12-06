# Adapted from POPJAM session replay. Copyright 2026 POPJAM. MIT.
"""Proof of sight for the watcher (§5.4): did it look at what it was shown?

The same rule as for video judges (monorepo ``AGENTS.md``): a failed check is an
evaluator failure, never a verdict. A report whose sight check fails is kept for
inspection, marked ``sight_failed``, and none of its findings are stored.

* **Frame codes.** Two keyframes of every render carry a random 4-character
  code in their caption strip. The report must list each with its frame time.
* **Clip codes.** Every clip shows one code in a corner box for 0.75 s. The
  report must list it with the time it appeared.
* **DOM probes.** Questions whose answers the recorded DOM knows and a frame
  shows, but the text track does not say: the heading on screen in a given
  frame, the navigation item marked current. Only asked when the renderer
  measured the element as visible in that frame, and only when page text is
  not masked.
* **Time anchoring.** A finding's time range must contain something the
  recording actually holds. A finding about a moment where nothing was
  recorded is dropped and counted.
"""

import random
import re
from dataclasses import dataclass, field, replace
from difflib import SequenceMatcher
from typing import Any

from pydantic import BaseModel, Field

from replay_jam.review.keyframes import FramePlan
from replay_jam.review.models import RenderManifest
from replay_jam.review.timeline import Timeline, clock

ALPHABET = "ACDEFHJKMNPRTUVWXY3479"
CODE_LENGTH = 4
MARKER_SECONDS = 0.75
CLIP_MARKER_MS = int(MARKER_SECONDS * 1000)
FRAME_TIME_TOLERANCE_MS = 1_500
CLIP_TIME_TOLERANCE_MS = 1_000
ANCHOR_SLACK_MS = 1_000
PROBE_COUNT = 2
_PROBE_QUESTIONS = {
    "heading": "What is the main heading on screen in the frame captioned t={clock}?",
    "selected_nav": "Which navigation item is highlighted as the current one in the frame captioned t={clock}?",
}


def new_code(rng: random.Random) -> str:
    return "".join(rng.choice(ALPHABET) for _ in range(CODE_LENGTH))


class CodeSighting(BaseModel):
    code: str = Field(description="The 4-character code, exactly as shown.")
    t_ms: int = Field(description="Milliseconds from the start of the recording at which it was shown.")


class ProbeAnswer(BaseModel):
    id: str = Field(description="The probe's id, as given in the request.")
    answer: str = Field(description="What the frame shows, in the words on screen.")


class SightReport(BaseModel):
    """What the watcher says it saw. The harness checks it; the watcher never says whether it passed."""

    frame_codes: list[CodeSighting] = Field(
        default_factory=list[CodeSighting],
        description="Every code drawn in a frame's caption strip (yellow, at the right), with that frame's time.",
    )
    clip_codes: list[CodeSighting] = Field(
        default_factory=list[CodeSighting],
        description="Every code shown in a corner box during a clip, with the recording time it appeared at.",
    )
    dom_probes: list[ProbeAnswer] = Field(
        default_factory=list[ProbeAnswer], description="One answer per probe asked."
    )


@dataclass(frozen=True)
class Probe:
    id: str
    frame_id: str
    t_ms: int
    kind: str
    question: str
    expected: str
    node_id: int


@dataclass
class SightCheck:
    ok: bool
    frame_codes: dict[str, Any] = field(default_factory=dict[str, Any])
    clip_codes: dict[str, Any] = field(default_factory=dict[str, Any])
    dom_probes: dict[str, Any] = field(default_factory=dict[str, Any])
    unanchored_findings: int = 0

    def as_record(self) -> dict[str, Any]:
        return {
            "ok": self.ok,
            "frame_codes": self.frame_codes,
            "clip_codes": self.clip_codes,
            "dom_probes": self.dom_probes,
            "unanchored_findings": self.unanchored_findings,
        }


def plan_probes(
    timeline: Timeline, plans: list[FramePlan], rng: random.Random, count: int = PROBE_COUNT
) -> list[Probe]:
    """Pick frames to ask about, and have the renderer measure the element each answer is read from."""
    if timeline.masked_text:
        return []
    candidates: list[tuple[FramePlan, Any]] = []
    for plan in plans:
        facts = [
            fact
            for fact in timeline.facts
            if fact.kind in _PROBE_QUESTIONS and fact.node_id is not None and fact.t_ms <= plan.t_ms
        ]
        route = timeline.route_at(plan.t_ms)
        # The newest fact of each kind, and only if the page has not moved on since.
        for kind in _PROBE_QUESTIONS:
            of_kind = [fact for fact in facts if fact.kind == kind]
            if (
                of_kind
                and of_kind[-1].route == route
                and not any(of_kind[-1].t_ms < at <= plan.t_ms for at, _ in timeline.routes)
            ):
                candidates.append((plan, of_kind[-1]))
    rng.shuffle(candidates)
    probes: list[Probe] = []
    seen: set[str] = set()
    for plan, fact in candidates:
        # Two probes with the same answer prove one look, not two.
        if fact.value in seen or len(probes) >= count * 3:
            continue
        seen.add(fact.value)
        if fact.node_id not in plan.nodes:
            plan.nodes.append(fact.node_id)
        probes.append(
            Probe(
                id=f"p{len(probes) + 1}",
                frame_id=plan.id,
                t_ms=plan.t_ms,
                kind=fact.kind,
                question=_PROBE_QUESTIONS[fact.kind].format(clock=clock(plan.t_ms)),
                expected=fact.value,
                node_id=fact.node_id,
            )
        )
    return probes


def confirm_probes(probes: list[Probe], manifest: RenderManifest, count: int = PROBE_COUNT) -> list[Probe]:
    """Keep the probes whose element the renderer measured as visible in its frame."""
    frames = {frame.id: frame for frame in manifest.frames}
    kept: list[Probe] = []
    for probe in probes:
        frame = frames.get(probe.frame_id)
        box = frame.nodes.get(str(probe.node_id)) if frame else None
        if box and box.get("hit") and box.get("visible_fraction", 0) >= 0.9:
            kept.append(replace(probe, id=f"p{len(kept) + 1}"))
        if len(kept) == count:
            break
    return kept


def _normal(text: str) -> str:
    return re.sub(r"[^a-z0-9 ]+", "", " ".join(text.lower().split()))


def _same_text(answer: str, expected: str) -> bool:
    a, e = _normal(answer), _normal(expected.rstrip("…"))
    if not a or not e:
        return False
    return e in a or SequenceMatcher(None, a, e).ratio() >= 0.85


def _check_codes(
    expected: list[tuple[str, int, int]], reported: list[CodeSighting], tolerance_ms: int
) -> dict[str, Any]:
    """``expected`` is ``(code, shown_from_ms, shown_to_ms)``."""
    matched = [
        code
        for code, start, end in expected
        if any(
            sighting.code.strip().upper() == code
            and start - tolerance_ms <= sighting.t_ms <= end + tolerance_ms
            for sighting in reported
        )
    ]
    return {
        "expected": len(expected),
        "matched": len(matched),
        "missed": [code for code, _, _ in expected if code not in matched],
        "reported": [f"{sighting.code}@{sighting.t_ms}" for sighting in reported],
    }


def check_sight(
    *,
    shown_frame_codes: list[tuple[str, int]],
    shown_clip_codes: list[tuple[str, int, int]],
    probes: list[Probe],
    reported: SightReport,
) -> SightCheck:
    """Compare what the watcher reported with what it was actually shown."""
    frames = _check_codes(
        [(code, at, at) for code, at in shown_frame_codes], reported.frame_codes, FRAME_TIME_TOLERANCE_MS
    )
    clips = _check_codes(shown_clip_codes, reported.clip_codes, CLIP_TIME_TOLERANCE_MS)
    answers = {answer.id: answer.answer for answer in reported.dom_probes}
    right = [probe.id for probe in probes if _same_text(answers.get(probe.id, ""), probe.expected)]
    dom = {
        "expected": len(probes),
        "matched": len(right),
        "missed": [
            {
                "id": probe.id,
                "question": probe.question,
                "expected": probe.expected,
                "answer": answers.get(probe.id, ""),
            }
            for probe in probes
            if probe.id not in right
        ],
    }
    ok = (
        frames["matched"] == frames["expected"]
        and clips["matched"] == clips["expected"]
        and dom["matched"] == dom["expected"]
        # Being shown nothing checkable is not a pass.
        and (frames["expected"] + clips["expected"] + dom["expected"]) > 0
    )
    return SightCheck(ok=ok, frame_codes=frames, clip_codes=clips, dom_probes=dom)


def is_anchored(timeline: Timeline, t_start_ms: int, t_end_ms: int) -> bool:
    """Does the recording hold anything in this range (give or take a second)?"""
    if (
        t_end_ms < t_start_ms
        or t_start_ms > timeline.duration_ms + ANCHOR_SLACK_MS
        or t_end_ms < -ANCHOR_SLACK_MS
    ):
        return False
    return timeline.has_event_in(t_start_ms - ANCHOR_SLACK_MS, t_end_ms + ANCHOR_SLACK_MS)
