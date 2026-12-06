"""Small synchronous transactions around a single asynchronous review worker."""

import secrets

from sqlalchemy import event
from sqlmodel import Session, SQLModel, create_engine

from replay_jam.config import Settings
from replay_jam.models import Project


def make_engine(settings: Settings):
    settings.data_dir.mkdir(parents=True, exist_ok=True, mode=0o700)
    kwargs = (
        {"connect_args": {"check_same_thread": False, "timeout": 30}}
        if settings.database.startswith("sqlite")
        else {}
    )
    engine = create_engine(settings.database, **kwargs)
    if settings.database.startswith("sqlite"):

        @event.listens_for(engine, "connect")
        def configure_sqlite(connection, _record):
            cursor = connection.cursor()
            cursor.execute("PRAGMA journal_mode=WAL")
            cursor.execute("PRAGMA foreign_keys=ON")
            cursor.close()

    SQLModel.metadata.create_all(engine)
    with Session(engine) as db:
        if db.get(Project, "default") is None:
            db.add(
                Project(
                    capture_key=f"rj_{secrets.token_urlsafe(24)}",
                    retention_days=settings.retention_days,
                    daily_review_limit=settings.daily_review_limit,
                )
            )
            db.commit()
    return engine
