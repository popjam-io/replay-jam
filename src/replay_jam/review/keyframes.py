# Adapted from POPJAM session replay. Copyright 2026 POPJAM. MIT.
"""Which moments of a recording to draw (§5.3).

Keyframe times come from events, not a clock: a replay is mostly a still page
with the information at the moments around actions. Each frame carries a
caption, drawn in a strip below the page area, that ties the picture to the
text track: ``t=03:12  /app/lab/:id  after click button "Generate"``.
"""

from dataclasses import dataclass, field

from replay_jam.review.timeline import Timeline, clock

BEFORE_CLICK_MS = 80
AFTER_CLICK_MS = 600
AFTER_NAVIGATION_MS = 700
AFTER_ERROR_MS = 300
PERIODIC_MS = 10_000
# Two frames closer than this show the same thing; the more telling one is kept.
MIN_SPACING_MS = 250
DEFAULT_MAX_FRAMES = 72


@dataclass
class FramePlan:
    t_ms: int
    caption: str
    priority: int
    """Lower is kept first when the budget is short."""
    pointer: tuple[int, int] | None = None
    nodes: list[int] = field(default_factory=list[int])
    code: str | None = None

    @property
    def id(self) -> str:
        return f"{self.t_ms:09d}"


def _caption(t_ms: int, route: str, what: str) -> str:
    return f"t={clock(t_ms)}  {route or '/'}  {what}"[:280]


def plan_keyframes(
    timeline: Timeline, *, t0_ms: int = 0, t1_ms: int | None = None, max_frames: int = DEFAULT_MAX_FRAMES
) -> list[FramePlan]:
    end = timeline.duration_ms if t1_ms is None else min(t1_ms, timeline.duration_ms)
    plans: list[FramePlan] = []

    def add(
        t_ms: int,
        what: str,
        priority: int,
        pointer: tuple[int, int] | None = None,
        nodes: list[int] | None = None,
    ) -> None:
        at = max(0, min(t_ms, timeline.duration_ms))
        if t0_ms <= at <= end:
            plans.append(
                FramePlan(
                    t_ms=at,
                    caption=_caption(at, timeline.route_at(at), what),
                    priority=priority,
                    pointer=pointer or timeline.pointer_at(at),
                    nodes=nodes or [],
                )
            )

    add(min(500, timeline.duration_ms), "start of the recording", 2)
    add(timeline.duration_ms, "end of the recording", 2)
    for entry in timeline.entries:
        label = entry.data.get("label", "")
        if (
            entry.kind == "click"
            and entry.node_id is not None
            and entry.x is not None
            and entry.y is not None
        ):
            where = (entry.x, entry.y)
            add(entry.t_ms - BEFORE_CLICK_MS, f"just before click {label}", 3, where, [entry.node_id])
            add(entry.t_ms + AFTER_CLICK_MS, f"after click {label}", 1, where, [entry.node_id])
        elif entry.kind == "navigation":
            add(entry.t_ms + AFTER_NAVIGATION_MS, f"after navigation to {entry.route}", 1)
        elif entry.kind == "page":
            add(entry.t_ms + AFTER_NAVIGATION_MS, "page drawn", 2)
        elif entry.kind == "error":
            add(entry.t_ms + AFTER_ERROR_MS, "after an error was thrown", 0)
        elif entry.kind == "request":
            add(entry.t_ms + AFTER_ERROR_MS, f"after {entry.text.split(' in ')[0]}", 0)
        elif entry.kind == "idle":
            idle_end = int(entry.data.get("t_end_ms", entry.t_ms))
            seconds = (idle_end - entry.t_ms) / 1000
            add(
                entry.t_ms + min(3000, (idle_end - entry.t_ms) // 2),
                f"{seconds:.0f}s without input begins",
                2,
            )
            add(idle_end - 100, f"end of {seconds:.0f}s without input", 1)
    for at in range(PERIODIC_MS, timeline.duration_ms, PERIODIC_MS):
        if not any(start <= at <= stop for start, stop in timeline.dead):
            add(at, "during activity", 4)

    plans.sort(key=lambda plan: (plan.t_ms, plan.priority))
    spaced: list[FramePlan] = []
    for plan in plans:
        if spaced and plan.t_ms - spaced[-1].t_ms < MIN_SPACING_MS:
            if plan.priority < spaced[-1].priority:
                spaced[-1] = plan
            continue
        spaced.append(plan)
    if len(spaced) > max_frames:
        keep = sorted(
            sorted(spaced, key=lambda plan: (plan.priority, plan.t_ms))[:max_frames],
            key=lambda plan: plan.t_ms,
        )
        return keep
    return spaced
