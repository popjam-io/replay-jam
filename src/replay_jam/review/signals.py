# Adapted from POPJAM session replay. Copyright 2026 POPJAM. MIT.
"""Friction signals derived from the text track, with no model (§5.4).

They run for every closed recording, cost nothing, and decide which recordings
are worth a watch (§7). Thresholds are starting values; the planted-defect eval
(§8) is where they are tuned.
"""

import itertools
from dataclasses import dataclass
from typing import Any

from replay_jam.review.timeline import Click, Timeline

SIGNALS_VERSION = 1

RAGE_CLICKS = 3
RAGE_WINDOW_MS = 1_000
RAGE_RADIUS_PX = 30
DEAD_CLICK_WINDOW_MS = 2_000
ERROR_AFTER_ACTION_MS = 5_000
BACK_AND_FORTH_MS = 20_000
FORM_LOOP_CLICKS = 3
FORM_LOOP_WINDOW_MS = 90_000
STALL_MS = 6_000

# Flows a user is expected to finish once started (frontend apps/app/src/routes).
# A recording that ends on one of these, without reaching what follows, is an abandon.
MULTI_STEP_ROUTES: tuple[str, ...] = (
    "/auth",
    "/auth/consent",
    "/auth/reset-password",
    "/app/checkout",
    "/app/campaigns/new",
    "/app/integrations/shopify/link",
    "/app/integrations/slack/link",
    "/app/integrations/whatsapp/link",
)


@dataclass(frozen=True)
class Signals:
    data: dict[str, Any]

    @property
    def counts(self) -> dict[str, int]:
        return self.data["counts"]

    def any(self, *names: str) -> bool:
        return any(self.counts.get(name, 0) > 0 for name in names)


def _rage(clicks: list[Click]) -> tuple[list[dict[str, Any]], set[int]]:
    found: list[dict[str, Any]] = []
    used: set[int] = set()
    index = 0
    while index < len(clicks):
        first = clicks[index]
        run = [first]
        for other in clicks[index + 1 :]:
            if other.t_ms - run[-1].t_ms > RAGE_WINDOW_MS:
                break
            if (other.x - first.x) ** 2 + (other.y - first.y) ** 2 <= RAGE_RADIUS_PX**2:
                run.append(other)
        if len(run) >= RAGE_CLICKS and run[RAGE_CLICKS - 1].t_ms - first.t_ms <= RAGE_WINDOW_MS:
            found.append(
                {
                    "t_start_ms": first.t_ms,
                    "t_end_ms": run[-1].t_ms,
                    "clicks": len(run),
                    "target": first.label,
                    "node_id": first.target_id,
                    "route": first.route,
                    "disabled": first.disabled,
                }
            )
            used.update(click.t_ms for click in run)
            index += len(run)
        else:
            index += 1
    return found, used


def _dead(timeline: Timeline, skip: set[int]) -> list[dict[str, Any]]:
    """Clicks on something meant to act that the page did not answer within two seconds."""
    found: list[dict[str, Any]] = []
    starts = sorted(request.t_start_ms for request in timeline.requests)
    for click in timeline.clicks:
        if click.t_ms in skip or not click.actionable or click.is_field:
            continue
        until = click.t_ms + DEAD_CLICK_WINDOW_MS
        if until > timeline.duration_ms:
            continue  # the recording ended before the window did
        # A response lands strictly after the click; small negative skew covers events stamped in the same tick.
        answered = any(click.t_ms - 20 <= at <= until for at in timeline.responses) or any(
            click.t_ms - 20 <= at <= until for at in starts
        )
        if not answered:
            found.append(
                {
                    "t_ms": click.t_ms,
                    "target": click.label,
                    "node_id": click.target_id,
                    "route": click.route,
                    "disabled": click.disabled,
                }
            )
    return found


def _form_loops(timeline: Timeline, rage_times: set[int]) -> list[dict[str, Any]]:
    """The same control pressed three or more times, apart, without the page ever moving on."""
    clicks = timeline.clicks
    found: list[dict[str, Any]] = []
    by_node: dict[tuple[int, str], list[Click]] = {}
    for click in clicks:
        if click.actionable and click.t_ms not in rage_times:
            by_node.setdefault((click.target_id, click.route), []).append(click)
    for (node_id, route), group in by_node.items():
        for start in range(len(group) - FORM_LOOP_CLICKS + 1):
            window = group[start : start + FORM_LOOP_CLICKS]
            spaced = all(b.t_ms - a.t_ms >= RAGE_WINDOW_MS for a, b in itertools.pairwise(window))
            moved = any(window[0].t_ms < at <= window[-1].t_ms for at, _ in timeline.routes)
            if spaced and not moved and window[-1].t_ms - window[0].t_ms <= FORM_LOOP_WINDOW_MS:
                same = [
                    click
                    for click in group
                    if window[0].t_ms <= click.t_ms <= window[0].t_ms + FORM_LOOP_WINDOW_MS
                ]
                found.append(
                    {
                        "t_start_ms": same[0].t_ms,
                        "t_end_ms": same[-1].t_ms,
                        "clicks": len(same),
                        "target": window[0].label,
                        "node_id": node_id,
                        "route": route,
                    }
                )
                break
    return found


def _back_and_forth(timeline: Timeline) -> list[dict[str, Any]]:
    """A to B to A within twenty seconds with nothing typed on the way: looking for something, not doing it."""
    routes = timeline.routes
    typed = [entry.t_ms for entry in timeline.entries if entry.kind == "input"]
    found: list[dict[str, Any]] = []
    index = 0
    while index + 2 < len(routes):
        (t_a, a), (_, b), (t_c, c) = routes[index], routes[index + 1], routes[index + 2]
        if a == c and a != b and t_c - t_a <= BACK_AND_FORTH_MS and not any(t_a < at < t_c for at in typed):
            # Extend over the whole bounce, A B A B A …
            end = index + 2
            while (
                end + 1 < len(routes)
                and routes[end + 1][1] == routes[end - 1][1]
                and routes[end + 1][0] - routes[end - 1][0] <= BACK_AND_FORTH_MS
            ):
                end += 1
            found.append(
                {"t_start_ms": t_a, "t_end_ms": routes[end][0], "between": [a, b], "hops": end - index}
            )
            index = end
        else:
            index += 1
    return found


def _errors_after_action(timeline: Timeline) -> list[dict[str, Any]]:
    found: list[dict[str, Any]] = []
    actions = [entry for entry in timeline.entries if entry.kind in {"click", "input", "navigation"}]
    for entry in timeline.entries:
        failed_request = entry.kind == "request" and entry.data.get("failed")
        if entry.kind != "error" and not failed_request:
            continue
        before = [action for action in actions if 0 <= entry.t_ms - action.t_ms <= ERROR_AFTER_ACTION_MS]
        if before:
            action = before[-1]
            found.append(
                {
                    "t_action_ms": action.t_ms,
                    "t_error_ms": entry.t_ms,
                    "action": action.text.split("  [")[0],
                    "error": entry.text,
                    "route": entry.route,
                }
            )
    return found


def _stalls(timeline: Timeline) -> list[dict[str, Any]]:
    """A click on something meant to act, then a long wait with no pointer, typing or scrolling.

    What waiting on a spinner or a slow answer looks like from the events alone.
    """
    found: list[dict[str, Any]] = []
    for start, end in timeline.dead:
        if end - start < STALL_MS:
            continue
        # The last thing done before the wait, whatever it was: only a control meant to act counts.
        before = [click for click in timeline.clicks if 0 <= start - click.t_ms <= 2_000]
        if before and before[-1].actionable:
            click = before[-1]
            found.append(
                {
                    "t_start_ms": click.t_ms,
                    "t_end_ms": end,
                    "target": click.label,
                    "node_id": click.target_id,
                    "route": click.route,
                }
            )
    return found


def derive_signals(timeline: Timeline) -> Signals:
    rage, rage_times = _rage(timeline.clicks)
    dead = _dead(timeline, rage_times)
    loops = _form_loops(timeline, rage_times)
    bounces = _back_and_forth(timeline)
    after = _errors_after_action(timeline)
    stalls = _stalls(timeline)
    failed = [
        {"t_ms": request.t_end_ms, "method": request.method, "path": request.path, "status": request.status}
        for request in timeline.requests
        if request.failed
    ]
    slow = [
        {
            "t_start_ms": request.t_start_ms,
            "t_end_ms": request.t_end_ms,
            "path": request.path,
            "duration_ms": request.duration_ms,
        }
        for request in timeline.requests
        if request.duration_ms >= 3_000
    ]
    last_route = timeline.routes[-1][1] if timeline.routes else ""
    abandon = (
        {"route": last_route, "t_ms": timeline.duration_ms}
        if any(last_route == flow or last_route.startswith(f"{flow}/") for flow in MULTI_STEP_ROUTES)
        else None
    )
    data: dict[str, Any] = {
        "version": SIGNALS_VERSION,
        "duration_ms": timeline.duration_ms,
        "active_ms": timeline.active_ms,
        "dead_time_ms": sum(end - start for start, end in timeline.dead),
        "routes": list(dict.fromkeys(route for _, route in timeline.routes))[:30],
        "rage_clicks": rage,
        "dead_clicks": dead,
        "form_loops": loops,
        "back_and_forth": bounces,
        "error_after_action": after,
        "stalls": stalls,
        "failed_requests": failed[:50],
        "slow_requests": slow[:50],
        "abandon": abandon,
        "masked_text": timeline.masked_text,
        "canvas_count": timeline.canvas_count,
        "iframe_count": timeline.iframe_count,
        "counts": {
            "rage_click": len(rage),
            "dead_click": len(dead),
            "form_loop": len(loops),
            "back_and_forth": len(bounces),
            "error_after_action": len(after),
            "stall": len(stalls),
            "js_error": timeline.errors,
            "failed_request": len(failed),
            "slow_request": len(slow),
            "abandon": 1 if abandon else 0,
            "click": len(timeline.clicks),
        },
    }
    return Signals(data=data)
