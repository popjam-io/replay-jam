"""Validate and reconstruct rrweb chunks with one shared time origin."""

from typing import Any

from .dom import DomMirror
from .timeline import build_timeline as make_timeline

MAX_EVENTS = 100_000
MAX_SEQ = 100_000


class ReplayFormatError(ValueError):
    """The recording cannot safely be interpreted."""


def _validate_tree(root: Any) -> int:
    if not isinstance(root, dict):
        raise ReplayFormatError("Full snapshots need a serialized DOM node.")
    stack = [(root, 0)]
    seen: set[int] = set()
    while stack:
        node, depth = stack.pop()
        if not isinstance(node, dict) or depth > 100 or len(seen) >= 30_000:
            raise ReplayFormatError("The snapshot exceeds the node or depth limit.")
        node_id = node.get("id")
        if not isinstance(node_id, int) or isinstance(node_id, bool) or node_id in seen:
            raise ReplayFormatError("Snapshot node IDs must be unique integers.")
        seen.add(node_id)
        if type(node.get("type")) is not int or node["type"] not in range(6):
            raise ReplayFormatError("Unsupported serialized DOM node type.")
        children = node.get("childNodes", [])
        if not isinstance(children, list):
            raise ReplayFormatError("Snapshot childNodes must be a list.")
        stack.extend((child, depth + 1) for child in children)
    return len(seen)


def load_replay(envelopes: list[dict[str, Any]]) -> dict[str, Any]:
    """Recover only increments with a known snapshot, preserving recording time zero.

    Input is canonical chunk envelopes in any order. Exact retries are collapsed;
    a reused sequence with different data is rejected. Unsupported versions are
    rejected rather than silently interpreted using today's schema.
    """
    chunks: dict[int, list[dict[str, Any]]] = {}
    count = 0
    serialized_nodes = 0
    for envelope in envelopes:
        if not isinstance(envelope, dict) or envelope.get("version") != 1:
            raise ReplayFormatError("Unsupported replay envelope version.")
        meta = envelope.get("meta")
        seq = meta.get("seq") if isinstance(meta, dict) else None
        if not isinstance(seq, int) or isinstance(seq, bool) or not 0 <= seq <= MAX_SEQ:
            raise ReplayFormatError("Replay chunk sequence must be a nonnegative bounded integer.")
        events = envelope.get("events")
        if not isinstance(events, list):
            raise ReplayFormatError("Replay events must be a list.")
        if seq in chunks:
            if chunks[seq] != events:
                raise ReplayFormatError("Conflicting replay chunk sequence.")
            continue
        count += len(events)
        if count > MAX_EVENTS:
            raise ReplayFormatError("The recording exceeds the event limit.")
        previous = -1
        for event in events:
            if not isinstance(event, dict):
                raise ReplayFormatError("Replay events must be objects.")
            stamp = event.get("timestamp")
            kind = event.get("type")
            if not isinstance(stamp, int) or isinstance(stamp, bool) or not 0 <= stamp <= 10**15:
                raise ReplayFormatError("Replay timestamps must be nonnegative milliseconds.")
            if stamp < previous:
                raise ReplayFormatError("Replay timestamps must be ordered within each chunk.")
            previous = stamp
            if not isinstance(kind, int) or isinstance(kind, bool) or kind not in range(8):
                raise ReplayFormatError("Unsupported rrweb event type.")
            data = event.get("data", {})
            if not isinstance(data, dict):
                raise ReplayFormatError("Replay event data must be an object.")
            if kind == 2:
                serialized_nodes += _validate_tree(data.get("node"))
            if kind == 3:
                if type(data.get("source")) is not int or data["source"] not in range(17):
                    raise ReplayFormatError("Unsupported rrweb incremental source.")
                if data["source"] == 0:
                    for field in ("adds", "removes", "texts", "attributes"):
                        changes = data.get(field, [])
                        if not isinstance(changes, list) or not all(
                            isinstance(item, dict) for item in changes
                        ):
                            raise ReplayFormatError("Malformed DOM mutation list.")
                    for added in data.get("adds", []):
                        serialized_nodes += _validate_tree(added.get("node"))
                        if type(added.get("parentId")) is not int:
                            raise ReplayFormatError("DOM mutations need integer parent IDs.")
            if serialized_nodes > 1_000_000:
                raise ReplayFormatError("The recording exceeds the serialized DOM limit.")
            if kind == 4 or (kind == 3 and data.get("source") == 4):
                for dimension in ("width", "height"):
                    value = data.get(dimension)
                    if not isinstance(value, (int, float)) or not 1 <= value <= 4096:
                        raise ReplayFormatError("Replay viewport dimensions must be between 1 and 4096.")
        chunks[seq] = events
    ordered = sorted(chunks.items())
    timestamps = [event["timestamp"] for _, events in ordered for event in events]
    origin = min(timestamps, default=0)
    if timestamps and max(timestamps) - origin > 7_200_000:
        raise ReplayFormatError("A recording may cover at most two hours.")
    result: list[dict[str, Any]] = []
    gaps: list[dict[str, int | None]] = []
    previous_seq: int | None = None
    waiting = True
    last_stamp: int | None = None
    mirror = DomMirror()
    for seq, events in ordered:
        if (previous_seq is None and seq != 0) or (previous_seq is not None and seq != previous_seq + 1):
            waiting = True
            gaps.append(
                {
                    "after_seq": previous_seq,
                    "before_seq": seq,
                    "from_ms": (last_stamp or origin) - origin,
                    "to_ms": None,
                }
            )
        previous_seq = seq
        for index, event in enumerate(events):
            if waiting:
                next_event = events[index + 1] if index + 1 < len(events) else None
                starts = event["type"] == 2 or (
                    event["type"] == 4 and next_event is not None and next_event["type"] == 2
                )
                if not starts:
                    continue
                waiting = False
                if gaps and gaps[-1]["to_ms"] is None:
                    gaps[-1]["to_ms"] = event["timestamp"] - origin
            # Sequence order is authoritative, but never render a backward clock.
            if last_stamp is not None and event["timestamp"] < last_stamp:
                raise ReplayFormatError("Replay timestamps must be ordered across chunks.")
            result.append(event)
            last_stamp = event["timestamp"]
            try:
                data = event.get("data", {})
                if event["type"] == 2:
                    mirror.apply_snapshot(data["node"])
                elif event["type"] == 3 and data.get("source") == 0:
                    mirror.apply_mutation(data)
            except (ValueError, TypeError, RecursionError, KeyError) as exc:
                raise ReplayFormatError("Invalid DOM mutation ancestry or payload.") from exc
    return {"events": result, "origin_ms": origin, "gaps": gaps}


def timeline_for(envelopes: list[dict[str, Any]]):
    loaded = load_replay(envelopes)
    gaps = [(gap["from_ms"], gap["to_ms"] or gap["from_ms"]) for gap in loaded["gaps"]]
    try:
        return make_timeline(loaded["events"], origin_ms=loaded["origin_ms"], gaps=gaps)
    except (ValueError, TypeError, KeyError, AttributeError, RecursionError, OverflowError) as exc:
        raise ReplayFormatError("Malformed rrweb event payload.") from exc


def build_timeline(envelopes: list[dict[str, Any]]) -> list[dict[str, Any]]:
    timeline = timeline_for(envelopes)
    return [{"t_ms": entry.t_ms, "kind": entry.kind, "text": entry.text} for entry in timeline.entries]
