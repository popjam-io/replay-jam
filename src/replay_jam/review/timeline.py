# Adapted from POPJAM session replay. Copyright 2026 POPJAM. MIT.
"""The text track: what happened in a recording, built from its events with no model (§5.4).

One line per thing a person would mention: a page load, a navigation, a click
and what was clicked, typing into a field (never the text), a scroll, a request
that failed or was slow, an error, a stretch where nothing happened. Times count
in milliseconds from the recording's first event, the same clock the renderer
and a report use.
"""

import itertools
import re
from dataclasses import dataclass, field
from typing import Any, cast
from urllib.parse import urlsplit

from replay_jam.review.dom import ELEMENT, TEXT, DomMirror

# rrweb event types and incremental sources (@pydantic/logfire-session-replay src/types.ts).
FULL_SNAPSHOT = 2
INCREMENTAL = 3
META = 4
CUSTOM = 5
SRC_MUTATION = 0
SRC_MOUSE_MOVE = 1
SRC_MOUSE_INTERACTION = 2
SRC_SCROLL = 3
SRC_VIEWPORT = 4
SRC_INPUT = 5
SRC_TOUCH_MOVE = 6
MOUSE_CLICK = 2
MOUSE_CONTEXT_MENU = 3
MOUSE_DBL_CLICK = 4
MOUSE_FOCUS = 5
# Keystrokes are not events: the recorder reports a field once, when it is left.
# Typing is assumed to have filled the time since the field was focused, at no
# slower than this per character.
_TYPING_MS_PER_CHAR = 250

# A stretch with no pointer, input, scroll or navigation event for longer than this is dead time.
DEAD_TIME_MS = 5_000
SLOW_REQUEST_MS = 3_000
# How long after a navigation the page is given to draw before its heading is read.
_SETTLE_MS = 800

_ID_SEGMENT = re.compile(
    r"^(?:[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}|\d+|[0-9a-f]{16,}|[A-Za-z0-9_-]{20,})$"
)


def route_of(url: str) -> str:
    """The path of a URL with id-like segments replaced, so the same screen is one route."""
    path = urlsplit(url).path or "/"
    parts = [":id" if _ID_SEGMENT.match(part) else part for part in path.split("/")]
    return "/".join(parts) or "/"


def clock(t_ms: int) -> str:
    seconds = max(0, t_ms) // 1000
    return f"{seconds // 60:02d}:{seconds % 60:02d}"


@dataclass
class TimelineEntry:
    t_ms: int
    kind: str  # page | navigation | click | input | scroll | resize | request | error | console | idle | gap
    text: str
    route: str = ""
    node_id: int | None = None
    x: int | None = None
    y: int | None = None
    data: dict[str, Any] = field(default_factory=dict[str, Any])

    def line(self) -> str:
        return f"{clock(self.t_ms)} [{self.t_ms} ms]  {self.text}"


@dataclass(frozen=True)
class Click:
    t_ms: int
    node_id: int
    target_id: int
    x: int
    y: int
    route: str
    label: str
    actionable: bool
    is_field: bool
    disabled: bool


@dataclass(frozen=True)
class Request:
    t_start_ms: int
    t_end_ms: int
    method: str
    url: str
    path: str
    status: int
    duration_ms: int
    failed: bool


@dataclass(frozen=True)
class PageFact:
    """Something the DOM knew at a moment and a frame of that moment shows (§5.4 DOM probes)."""

    t_ms: int
    kind: str  # heading | selected_nav | clicked_label
    value: str
    route: str
    node_id: int | None = None


@dataclass
class Timeline:
    origin_ms: int
    duration_ms: int = 0
    active_ms: int = 0
    viewport: tuple[int, int] = (0, 0)
    entries: list[TimelineEntry] = field(default_factory=list[TimelineEntry])
    clicks: list[Click] = field(default_factory=list[Click])
    requests: list[Request] = field(default_factory=list[Request])
    mutations: list[int] = field(default_factory=list[int])
    responses: list[int] = field(default_factory=list[int])
    """Times of anything a page does in answer to a click: a mutation, a navigation, an input, a scroll."""
    activity: list[int] = field(default_factory=list[int])
    pointer: list[tuple[int, int, int]] = field(default_factory=list[tuple[int, int, int]])
    facts: list[PageFact] = field(default_factory=list[PageFact])
    routes: list[tuple[int, str]] = field(default_factory=list[tuple[int, str]])
    dead: list[tuple[int, int]] = field(default_factory=list[tuple[int, int]])
    gaps: list[tuple[int, int]] = field(default_factory=list[tuple[int, int]])
    masked_text: bool = False
    canvas_count: int = 0
    iframe_count: int = 0
    errors: int = 0

    def route_at(self, t_ms: int) -> str:
        current = ""
        for at, route in self.routes:
            if at > t_ms:
                break
            current = route
        return current

    def pointer_at(self, t_ms: int) -> tuple[int, int] | None:
        found: tuple[int, int] | None = None
        for at, x, y in self.pointer:
            if at > t_ms:
                break
            found = (x, y)
        return found

    def has_event_in(self, t0_ms: int, t1_ms: int) -> bool:
        return any(t0_ms <= entry.t_ms <= t1_ms for entry in self.entries)


def _masked(mirror: DomMirror) -> bool:
    """Is page text masked? Masked text arrives as runs of ``*``."""
    letters = stars = 0
    for node in mirror.nodes.values():
        if node.type != TEXT or not node.text.strip():
            continue
        parent = mirror.nodes.get(node.parent) if node.parent is not None else None
        if parent is not None and parent.tag in {"style", "script", "title"}:
            continue
        stars += node.text.count("*")
        letters += sum(1 for char in node.text if char.isalnum())
    return stars > 20 and stars > letters * 3


def _network(payload: dict[str, Any], t_ms: int) -> Request:
    duration = int(payload.get("durationMs") or 0)
    status = int(payload.get("status") or 0)
    url = str(payload.get("url") or "")
    return Request(
        t_start_ms=t_ms - duration,
        t_end_ms=t_ms,
        method=str(payload.get("method") or "GET").upper(),
        url=url,
        path=route_of(url),
        status=status,
        duration_ms=duration,
        failed=payload.get("failed") is True or status >= 400 or status == 0,
    )


def _error_text(payload: dict[str, Any]) -> str:
    message = payload.get("message") or payload.get("name") or "error"
    return " ".join(str(message).split())[:300]


class _Builder:
    def __init__(self, origin_ms: int) -> None:
        self.timeline = Timeline(origin_ms=origin_ms)
        self.mirror = DomMirror()
        self.route = ""
        self.pending_facts: list[int] = []
        self.focused: dict[int, int] = {}
        self.scroll: dict[str, Any] | None = None

    def add(self, entry: TimelineEntry) -> None:
        entry.route = entry.route or self.route
        self.timeline.entries.append(entry)

    def set_route(self, t_ms: int, url: str) -> None:
        self.route = route_of(url)
        self.timeline.routes.append((t_ms, self.route))
        self.pending_facts.append(t_ms + _SETTLE_MS)

    def capture_facts(self, until_ms: int) -> None:
        """Read the page's heading once a navigation has had time to draw."""
        while self.pending_facts and self.pending_facts[0] <= until_ms:
            at = self.pending_facts.pop(0)
            if heading := self.mirror.heading_node():
                self.timeline.facts.append(
                    PageFact(t_ms=at, kind="heading", value=heading[1], route=self.route, node_id=heading[0])
                )
            if selected := self.mirror.selected_nav_node():
                self.timeline.facts.append(
                    PageFact(
                        t_ms=at, kind="selected_nav", value=selected[1], route=self.route, node_id=selected[0]
                    )
                )

    def flush_scroll(self) -> None:
        if self.scroll is None:
            return
        scroll, self.scroll = self.scroll, None
        delta = scroll["y"] - scroll["y0"]
        if abs(delta) < 40:
            return
        direction = "down" if delta > 0 else "up"
        seconds = (scroll["t1"] - scroll["t0"]) / 1000
        self.add(
            TimelineEntry(
                t_ms=scroll["t0"],
                kind="scroll",
                text=f"scroll {direction} {abs(delta)}px over {seconds:.1f}s",
                data={"delta_y": delta, "t_end_ms": scroll["t1"]},
            )
        )

    def mouse(self, t_ms: int, data: dict[str, Any]) -> None:
        kind = data.get("type")
        node_id = data.get("id")
        if not isinstance(node_id, int):
            return
        if kind == MOUSE_FOCUS:
            self.focused[node_id] = t_ms
        if kind not in {MOUSE_CLICK, MOUSE_DBL_CLICK, MOUSE_CONTEXT_MENU}:
            return
        target_id = self.mirror.target(node_id)
        info = self.mirror.describe(target_id)
        x, y = round(float(data.get("x") or 0)), round(float(data.get("y") or 0))
        label = info.label() if info else f"node {node_id}"
        verb = {MOUSE_CLICK: "click", MOUSE_DBL_CLICK: "double click", MOUSE_CONTEXT_MENU: "right click"}[
            kind
        ]
        suffix = " (marked disabled)" if info and info.disabled else ""
        path = f"  <{info.path}>" if info and info.path else ""
        self.add(
            TimelineEntry(
                t_ms=t_ms,
                kind="click",
                text=f"{verb} {label}{suffix}{path}  [node {target_id} at {x},{y}]",
                node_id=target_id,
                x=x,
                y=y,
                data={"label": label, "disabled": bool(info and info.disabled)},
            )
        )
        self.timeline.pointer.append((t_ms, x, y))
        if kind == MOUSE_CLICK:
            self.timeline.clicks.append(
                Click(
                    t_ms=t_ms,
                    node_id=node_id,
                    target_id=target_id,
                    x=x,
                    y=y,
                    route=self.route,
                    label=label,
                    actionable=bool(info and info.actionable),
                    is_field=bool(info and info.is_field),
                    disabled=bool(info and info.disabled),
                )
            )
            if info and info.name:
                self.timeline.facts.append(
                    PageFact(t_ms=t_ms, kind="clicked_label", value=info.name, route=self.route)
                )

    def incremental(self, t_ms: int, data: dict[str, Any]) -> None:
        source = data.get("source")
        timeline = self.timeline
        if source != SRC_SCROLL:
            self.flush_scroll()
        if source == SRC_MUTATION:
            if self.mirror.apply_mutation(data):
                timeline.mutations.append(t_ms)
                timeline.responses.append(t_ms)
        elif source in {SRC_MOUSE_MOVE, SRC_TOUCH_MOVE}:
            timeline.activity.append(t_ms)
            for position in cast("list[dict[str, Any]]", data.get("positions") or []):
                # Positions carry a negative offset from the event's own time.
                at = t_ms + int(position.get("timeOffset") or 0)
                timeline.pointer.append(
                    (at, round(float(position.get("x") or 0)), round(float(position.get("y") or 0)))
                )
        elif source == SRC_MOUSE_INTERACTION:
            timeline.activity.append(t_ms)
            self.mouse(t_ms, data)
        elif source == SRC_SCROLL:
            timeline.activity.append(t_ms)
            timeline.responses.append(t_ms)
            y = round(float(data.get("y") or 0))
            if self.scroll is None or self.scroll["id"] != data.get("id") or t_ms - self.scroll["t1"] > 1500:
                self.flush_scroll()
                self.scroll = {"id": data.get("id"), "t0": t_ms, "t1": t_ms, "y0": y, "y": y}
            else:
                self.scroll.update(t1=t_ms, y=y)
        elif source == SRC_VIEWPORT:
            width, height = int(data.get("width") or 0), int(data.get("height") or 0)
            timeline.viewport = (width, height)
            self.add(TimelineEntry(t_ms=t_ms, kind="resize", text=f"viewport resized to {width}x{height}"))
        elif source == SRC_INPUT:
            timeline.activity.append(t_ms)
            timeline.responses.append(t_ms)
            node_id = data.get("id")
            info = self.mirror.describe(node_id) if isinstance(node_id, int) else None
            label = info.label() if info else "field"
            value = data.get("text")
            focused_at = self.focused.get(node_id) if isinstance(node_id, int) else None
            if focused_at is not None and isinstance(value, str):
                typing_until = min(t_ms, focused_at + len(value) * _TYPING_MS_PER_CHAR)
                timeline.activity.extend(range(focused_at, typing_until, 1000))
            detail = (
                "toggled"
                if info and info.role in {"checkbox", "radio"}
                else f"{len(value)} characters, masked"
                if isinstance(value, str)
                else "changed"
            )
            previous = timeline.entries[-1] if timeline.entries else None
            if (
                previous
                and previous.kind == "input"
                and previous.node_id == node_id
                and t_ms - previous.t_ms < 2000
            ):
                previous.text = f"type into {label} ({detail})"
                return
            self.add(
                TimelineEntry(
                    t_ms=t_ms,
                    kind="input",
                    text=f"type into {label} ({detail})",
                    node_id=node_id if isinstance(node_id, int) else None,
                )
            )

    def custom(self, t_ms: int, data: dict[str, Any]) -> None:
        tag = data.get("tag")
        raw = data.get("payload")
        payload = cast("dict[str, Any]", raw) if isinstance(raw, dict) else {}
        timeline = self.timeline
        if tag == "logfire.navigation":
            url = str(payload.get("url") or "")
            timeline.activity.append(t_ms)
            timeline.responses.append(t_ms)
            self.set_route(t_ms, url)
            self.add(
                TimelineEntry(
                    t_ms=t_ms,
                    kind="navigation",
                    text=f"navigate to {self.route} ({payload.get('kind') or 'push'})",
                    data={"kind": payload.get("kind")},
                )
            )
        elif tag == "logfire.network":
            request = _network(payload, t_ms)
            timeline.requests.append(request)
            if request.failed or request.duration_ms >= SLOW_REQUEST_MS:
                outcome = "failed, no response" if request.status == 0 else f"{request.status}"
                slow = ", slow" if request.duration_ms >= SLOW_REQUEST_MS else ""
                self.add(
                    TimelineEntry(
                        t_ms=t_ms,
                        kind="request",
                        text=f"request {request.method} {request.path} → {outcome} in {request.duration_ms} ms{slow}",
                        data={
                            "status": request.status,
                            "duration_ms": request.duration_ms,
                            "failed": request.failed,
                            "path": request.path,
                            "t_start_ms": request.t_start_ms,
                        },
                    )
                )
        elif tag == "logfire.error":
            timeline.errors += 1
            self.add(
                TimelineEntry(
                    t_ms=t_ms,
                    kind="error",
                    text=f"error: {_error_text(payload)}",
                    data={"message": _error_text(payload)},
                )
            )
        elif tag == "logfire.console":
            level = str(payload.get("level") or "log")
            if level in {"warn", "error"}:
                args = payload.get("args")
                message = (
                    " ".join(str(arg) for arg in cast("list[Any]", args))[:300]
                    if isinstance(args, list)
                    else ""
                )
                self.add(
                    TimelineEntry(
                        t_ms=t_ms,
                        kind="console",
                        text=f"console.{level}: {' '.join(message.split())}",
                        data={"level": level},
                    )
                )

    def snapshot(self, t_ms: int, data: dict[str, Any]) -> None:
        tree = data.get("node")
        if not isinstance(tree, dict):
            return
        self.mirror.apply_snapshot(cast("dict[str, Any]", tree))
        timeline = self.timeline
        timeline.masked_text = timeline.masked_text or _masked(self.mirror)
        timeline.canvas_count = max(timeline.canvas_count, self.mirror.count("canvas"))
        timeline.iframe_count = max(timeline.iframe_count, self.mirror.count("iframe"))
        elements = sum(1 for node in self.mirror.nodes.values() if node.type == ELEMENT)
        self.add(
            TimelineEntry(
                t_ms=t_ms, kind="page", text=f"page drawn at {self.route or '/'} ({elements} elements)"
            )
        )


def build_timeline(
    events: list[dict[str, Any]], *, origin_ms: int, gaps: list[tuple[int, int]] | None = None
) -> Timeline:
    """Build the text track from playable events (already in time order, lost ranges removed)."""
    builder = _Builder(origin_ms)
    timeline = builder.timeline
    timeline.gaps = list(gaps or [])
    last_ms = 0
    for event in events:
        t_ms = int(event.get("timestamp", origin_ms)) - origin_ms
        last_ms = max(last_ms, t_ms)
        raw = event.get("data")
        data = cast("dict[str, Any]", raw) if isinstance(raw, dict) else {}
        builder.capture_facts(t_ms)
        kind = event.get("type")
        if kind == META:
            width, height = int(data.get("width") or 0), int(data.get("height") or 0)
            if width and height:
                timeline.viewport = (width, height)
            builder.flush_scroll()
            builder.set_route(t_ms, str(data.get("href") or ""))
        elif kind == FULL_SNAPSHOT:
            builder.flush_scroll()
            builder.snapshot(t_ms, data)
        elif kind == INCREMENTAL:
            builder.incremental(t_ms, data)
        elif kind == CUSTOM:
            builder.flush_scroll()
            builder.custom(t_ms, data)
    builder.flush_scroll()
    builder.capture_facts(last_ms + _SETTLE_MS)
    timeline.duration_ms = last_ms

    for start, end in timeline.gaps:
        timeline.entries.append(
            TimelineEntry(
                t_ms=start,
                kind="gap",
                text=f"recording lost for {(end - start) / 1000:.1f}s (chunk not received)",
                data={"t_end_ms": end},
            )
        )
    marks = sorted({0, *timeline.activity, last_ms})
    for before, after in itertools.pairwise(marks):
        if after - before > DEAD_TIME_MS:
            timeline.dead.append((before, after))
            timeline.entries.append(
                TimelineEntry(
                    t_ms=before,
                    kind="idle",
                    text=f"no pointer, typing or scrolling for {(after - before) / 1000:.1f}s",
                    route=timeline.route_at(before),
                    data={"t_end_ms": after},
                )
            )
    timeline.active_ms = max(0, last_ms - sum(end - start for start, end in timeline.dead))
    timeline.entries.sort(key=lambda entry: entry.t_ms)
    timeline.pointer.sort(key=lambda item: item[0])
    return timeline


def render_text(
    timeline: Timeline,
    *,
    t0_ms: int = 0,
    t1_ms: int | None = None,
    kinds: set[str] | None = None,
    limit: int = 400,
) -> str:
    """The text track for a time range, one line per entry."""
    end = timeline.duration_ms if t1_ms is None else t1_ms
    lines: list[str] = []
    route = None
    for entry in timeline.entries:
        if entry.t_ms < t0_ms or entry.t_ms > end or (kinds and entry.kind not in kinds):
            continue
        if entry.route and entry.route != route:
            route = entry.route
            lines.append(f"── {route}")
        lines.append(entry.line())
        if len(lines) >= limit:
            lines.append(f"… cut at {limit} lines; ask for a narrower range")
            break
    return "\n".join(lines) if lines else "(nothing recorded in this range)"
