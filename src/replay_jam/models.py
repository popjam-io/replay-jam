"""Portable index. Recording bytes live in a private local volume."""

from datetime import UTC, datetime
from typing import Any
from uuid import uuid4

from sqlalchemy import JSON, Column
from sqlmodel import Field, SQLModel


def utcnow() -> datetime:
    return datetime.now(UTC)


def new_id() -> str:
    return str(uuid4())


class Project(SQLModel, table=True):
    id: str = Field(default="default", primary_key=True)
    name: str = "My site"
    capture_key: str
    allowed_origins: list[str] = Field(default_factory=list, sa_column=Column(JSON, nullable=False))
    retention_days: int = 14
    daily_review_limit: int = 20
    demo_seeded: bool = False


class Recording(SQLModel, table=True):
    id: str = Field(primary_key=True)
    title: str = "Untitled session"
    url: str = ""
    started_at: datetime = Field(default_factory=utcnow, index=True)
    received_at: datetime = Field(default_factory=utcnow)
    origin_ms: int = 0
    last_ms: int = 0
    duration_ms: int = 0
    active_ms: int = 0
    event_count: int = 0
    byte_count: int = 0
    viewport: dict[str, int] = Field(
        default_factory=lambda: {"width": 1280, "height": 800}, sa_column=Column(JSON)
    )
    status: str = "recording"
    is_demo: bool = False
    viewed: bool = False
    error: str | None = None
    report: dict[str, Any] | None = Field(default=None, sa_column=Column(JSON))
    timeline: list[dict[str, Any]] = Field(default_factory=list, sa_column=Column(JSON))


class Chunk(SQLModel, table=True):
    session_id: str = Field(primary_key=True, index=True)
    seq: int = Field(primary_key=True)
    sha256: str
    size: int
    path: str


class ReviewJob(SQLModel, table=True):
    id: str = Field(default_factory=new_id, primary_key=True)
    session_id: str = Field(index=True)
    status: str = Field(default="queued", index=True)
    stage: str = "Waiting for review"
    error: str | None = None
    attempts: int = 0
    created_at: datetime = Field(default_factory=utcnow, index=True)
    completed_at: datetime | None = None
    available_at: datetime = Field(default_factory=utcnow, index=True)
    cost_usd: float | None = None


class Finding(SQLModel, table=True):
    id: str = Field(default_factory=new_id, primary_key=True)
    session_id: str = Field(index=True)
    kind: str
    severity: str
    title: str
    what_happened: str
    t_start_ms: int
    t_end_ms: int
    route: str = ""
    evidence: list[dict[str, Any]] = Field(default_factory=list, sa_column=Column(JSON))
    repro_steps: list[str] = Field(default_factory=list, sa_column=Column(JSON))
    suggested_issue: dict[str, Any] | None = Field(default=None, sa_column=Column(JSON))
    human_verdict: str | None = None
