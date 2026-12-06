"""Only bundled synthetic fixtures seed the first experience."""

import hashlib
import json
from datetime import UTC, datetime
from uuid import UUID

from sqlmodel import Session

from replay_jam.config import Settings, sanitized_url
from replay_jam.models import Chunk, Finding, Project, Recording
from replay_jam.storage import erase_recording, put_chunk, replay_data, timeline_data


def seed_fixtures(engine, settings: Settings, *, reset: bool = False) -> int:
    if not settings.fixtures_dir.is_dir():
        return 0
    count = 0
    with Session(engine) as db:
        project = db.get(Project, "default")
        if project is None or project.demo_seeded and not reset:
            return 0
        for path in sorted(settings.fixtures_dir.glob("*.json")):
            fixture = json.loads(path.read_text())
            if not isinstance(fixture, dict) or "envelopes" not in fixture:
                continue
            session_id = str(UUID(fixture["id"]))
            previous = db.get(Recording, session_id)
            if previous:
                if not previous.is_demo:
                    continue
                if not reset:
                    continue
                erase_recording(db, settings, previous)
                db.flush()
            envelopes = fixture["envelopes"]
            parsed = replay_data(envelopes)
            events = parsed["events"]
            origin_ms = parsed["origin_ms"]
            end_ms = max((event.get("timestamp", origin_ms) for event in events), default=origin_ms)
            report = dict(fixture.get("report") or {})
            report["is_demo"] = True
            report.setdefault("model", "Illustrative example, not a live analysis")
            report.setdefault("cost_usd", None)
            report.setdefault("duration_ms", 0)
            recording = Recording(
                id=session_id,
                title=fixture.get("title", "Synthetic demo session")[:300],
                url=sanitized_url(fixture.get("url", "")),
                started_at=datetime.fromtimestamp(origin_ms / 1000, UTC),
                origin_ms=origin_ms,
                last_ms=end_ms,
                duration_ms=max(0, end_ms - origin_ms),
                active_ms=max(0, end_ms - origin_ms),
                event_count=len(events),
                viewport=fixture.get("viewport", {"width": 1280, "height": 800}),
                status="reviewed",
                is_demo=True,
                report=report,
                timeline=fixture.get("timeline") or timeline_data(envelopes),
            )
            db.add(recording)
            for envelope in envelopes:
                seq = envelope["meta"]["seq"]
                data = json.dumps(envelope, separators=(",", ":")).encode()
                stored_path = put_chunk(settings, session_id, seq, data)
                db.add(
                    Chunk(
                        session_id=session_id,
                        seq=seq,
                        sha256=hashlib.sha256(data).hexdigest(),
                        size=len(data),
                        path=stored_path,
                    )
                )
                recording.byte_count += len(data)
            for item in fixture.get("findings", []):
                values = {
                    key: value
                    for key, value in item.items()
                    if key in Finding.model_fields and key not in {"id", "session_id"}
                }
                db.add(Finding(session_id=session_id, **values))
            count += 1
        project.demo_seeded = True
        db.add(project)
        db.commit()
    return count
