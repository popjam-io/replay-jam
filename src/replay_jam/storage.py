"""Private files, byte-identical capture retries and shared replay parsing."""

import json
import os
import shutil
from pathlib import Path
from typing import Any
from uuid import UUID, uuid4

from sqlmodel import Session, select

from replay_jam.config import Settings
from replay_jam.models import Chunk, Finding, Recording, ReviewJob


def recording_dir(settings: Settings, session_id: str) -> Path:
    # All callers, including fixture loading, must use UUID recording ids.
    return settings.data_dir.resolve() / "recordings" / str(UUID(session_id))


def put_chunk(settings: Settings, session_id: str, seq: int, data: bytes) -> str:
    directory = recording_dir(settings, session_id) / "chunks"
    directory.mkdir(parents=True, exist_ok=True, mode=0o700)
    target = directory / f"{seq:06d}.json"
    temporary = directory / f".{uuid4()}.tmp"
    try:
        temporary.write_bytes(data)
        os.chmod(temporary, 0o600)
        os.replace(temporary, target)
    finally:
        temporary.unlink(missing_ok=True)
    return str(target.relative_to(settings.data_dir.resolve()))


def load_envelopes(db: Session, settings: Settings, session_id: str) -> list[dict[str, Any]]:
    rows = db.exec(select(Chunk).where(Chunk.session_id == session_id).order_by(Chunk.seq)).all()
    root = settings.data_dir.resolve()
    envelopes = []
    for row in rows:
        target = (root / row.path).resolve()
        if not target.is_relative_to(root):
            raise ValueError("Invalid stored chunk path")
        envelope = json.loads(target.read_text())
        envelope.setdefault("meta", {})["seq"] = row.seq
        envelopes.append(envelope)
    return envelopes


def replay_data(envelopes: list[dict[str, Any]]) -> dict[str, Any]:
    from replay_jam.review import load_replay

    return load_replay(envelopes)


def timeline_data(envelopes: list[dict[str, Any]]) -> list[dict[str, Any]]:
    from replay_jam.review import build_timeline

    return build_timeline(envelopes)


def erase_recording(db: Session, settings: Settings, recording: Recording) -> None:
    """Erase private files first, then all index rows in the caller's transaction."""
    directory = recording_dir(settings, recording.id)
    if directory.exists():
        shutil.rmtree(directory)
    for model in (Chunk, Finding, ReviewJob):
        for row in db.exec(select(model).where(model.session_id == recording.id)).all():
            db.delete(row)
    db.delete(recording)


def clean_interrupted_files(engine, settings: Settings) -> None:
    """Run before accepting requests: clear files left by an interrupted transaction.

    Chunk writes precede the index transaction. A process kill in between may
    leave an unindexed object; that object must not outlive the retention system.
    Review scratch files are also transient and never public replay evidence.
    """
    root = settings.data_dir.resolve() / "recordings"
    if not root.is_dir():
        return
    with Session(engine) as db:
        recordings = {row.id for row in db.exec(select(Recording)).all()}
        chunks = {row.path for row in db.exec(select(Chunk)).all()}
    for directory in root.iterdir():
        try:
            canonical = str(UUID(directory.name))
        except ValueError:
            continue
        if not directory.is_dir() or directory.is_symlink():
            continue
        if canonical not in recordings:
            shutil.rmtree(directory)
            continue
        chunk_dir = directory / "chunks"
        if chunk_dir.is_dir():
            for path in chunk_dir.iterdir():
                if path.is_file() and str(path.relative_to(settings.data_dir.resolve())) not in chunks:
                    path.unlink()
        work = directory / "work"
        if work.is_dir():
            shutil.rmtree(work)
