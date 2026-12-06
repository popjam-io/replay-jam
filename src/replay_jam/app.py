"""Standalone API, private dashboard and write-only browser capture."""

import hashlib
import hmac
import json
import math
import time
from collections import deque
from contextlib import asynccontextmanager
from datetime import UTC, datetime
from typing import Annotated, Any, Literal
from uuid import UUID

import anyio
from fastapi import Depends, FastAPI, HTTPException, Query, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse
from pydantic import BaseModel, ConfigDict, Field, field_validator
from sqlalchemy import func
from sqlmodel import Session, select

from replay_jam import __version__
from replay_jam.auth import COOKIE_NAME, SESSION_SECONDS, require_admin, same_origin, session_cookie
from replay_jam.config import Settings, origin_of, sanitized_url
from replay_jam.database import make_engine
from replay_jam.fixtures import seed_fixtures
from replay_jam.jobs import worker_loop
from replay_jam.models import Chunk, Finding, Project, Recording, ReviewJob, utcnow
from replay_jam.review import ReplayFormatError
from replay_jam.storage import (
    clean_interrupted_files,
    erase_recording,
    load_envelopes,
    put_chunk,
    replay_data,
    timeline_data,
)


class StrictBody(BaseModel):
    model_config = ConfigDict(extra="forbid")


class LoginBody(StrictBody):
    token: str = Field(max_length=1000)


class ConfigPatch(StrictBody):
    name: str | None = Field(default=None, min_length=1, max_length=100)
    allowed_origins: list[str] | None = Field(default=None, max_length=30)
    retention_days: int | None = Field(default=None, ge=1, le=365)
    daily_review_limit: int | None = Field(default=None, ge=1, le=1000)

    @field_validator("allowed_origins")
    @classmethod
    def valid_origins(cls, value):
        return sorted({origin_of(item) for item in value}) if value is not None else None


class ViewedBody(StrictBody):
    viewed: bool


class FeedbackBody(StrictBody):
    verdict: Literal["useful", "incorrect"] | None


def iso(value: datetime | None) -> str | None:
    return value.replace(tzinfo=UTC).isoformat().replace("+00:00", "Z") if value else None


def project_for(db: Session) -> Project:
    project = db.get(Project, "default")
    if project is None:
        raise HTTPException(503, "Project configuration is unavailable")
    return project


def recording_for(db: Session, session_id: str) -> Recording:
    recording = db.get(Recording, session_id)
    if recording is None:
        raise HTTPException(404, "Session not found")
    return recording


def session_json(db: Session, recording: Recording) -> dict[str, Any]:
    count = db.exec(select(func.count()).select_from(Finding).where(Finding.session_id == recording.id)).one()
    return {
        "id": recording.id,
        "title": recording.title,
        "url": recording.url,
        "started_at": iso(recording.started_at),
        "duration_ms": recording.duration_ms,
        "active_ms": recording.active_ms,
        "event_count": recording.event_count,
        "viewport": recording.viewport,
        "status": recording.status,
        "is_demo": recording.is_demo,
        "viewed": recording.viewed,
        "finding_count": count,
        "error": recording.error,
    }


def job_json(job: ReviewJob | None) -> dict[str, Any] | None:
    if job is None:
        return None
    return {
        "id": job.id,
        "session_id": job.session_id,
        "status": job.status,
        "stage": job.stage,
        "error": job.error,
        "attempts": job.attempts,
        "created_at": iso(job.created_at),
        "completed_at": iso(job.completed_at),
        "cost_usd": job.cost_usd,
    }


def config_json(project: Project, settings: Settings) -> dict[str, Any]:
    return {
        "project": {
            "id": project.id,
            "name": project.name,
            "capture_key": project.capture_key,
            "allowed_origins": project.allowed_origins,
        },
        "model": settings.model,
        "model_configured": settings.model_configured,
        "retention_days": project.retention_days,
        "daily_review_limit": project.daily_review_limit,
        "public_url": settings.public_url,
        "demo_mode": settings.demo_mode,
    }


def refresh_timeline(db: Session, settings: Settings, recording: Recording) -> None:
    envelopes = load_envelopes(db, settings, recording.id)
    recording.timeline = timeline_data(envelopes)
    events = replay_data(envelopes)["events"]
    stamps = sorted(event["timestamp"] for event in events)
    # Treat a gap of more than 30s as idle; this is descriptive, not an AI verdict.
    recording.active_ms = int(
        sum(min(30_000, max(0, b - a)) for a, b in zip(stamps, stamps[1:], strict=False))
    )
    db.add(recording)


def _rate_limit(bucket: deque[float], limit: int) -> None:
    now = time.monotonic()
    while bucket and bucket[0] <= now - 60:
        bucket.popleft()
    if len(bucket) >= limit:
        raise HTTPException(429, "Too many requests. Try again shortly.", headers={"Retry-After": "60"})
    bucket.append(now)


def _capture_origin(request: Request, project: Project) -> str:
    try:
        value = origin_of(request.headers.get("origin", ""))
    except ValueError:
        raise HTTPException(403, "Capture requires an allowed site Origin") from None
    if value not in project.allowed_origins:
        raise HTTPException(403, "This site origin is not allowed")
    return value


def _cors(origin: str) -> dict[str, str]:
    return {"Access-Control-Allow-Origin": origin, "Vary": "Origin"}


async def _body(request: Request, limit: int) -> bytes:
    result = bytearray()
    async for part in request.stream():
        result.extend(part)
        if len(result) > limit:
            raise HTTPException(413, "Replay chunk exceeds the size limit")
    return bytes(result)


def _validate_envelope(data: bytes, seq: int, settings: Settings) -> dict[str, Any]:
    try:
        envelope = json.loads(data)
    except (ValueError, RecursionError):
        raise HTTPException(400, "Replay chunk must be valid JSON") from None
    if not isinstance(envelope, dict) or envelope.get("version") != 1:
        raise HTTPException(400, "Unsupported replay format; expected version 1")
    meta = envelope.get("meta")
    events = envelope.get("events")
    if not isinstance(meta, dict) or type(meta.get("seq")) is not int or meta["seq"] != seq:
        raise HTTPException(400, "Chunk sequence must match meta.seq")
    if not isinstance(events, list) or not events or len(events) > settings.max_events_per_chunk:
        raise HTTPException(400, "Replay chunk has an invalid event count")
    for event in events:
        if not isinstance(event, dict) or type(event.get("type")) is not int or not 0 <= event["type"] <= 6:
            raise HTTPException(400, "Replay chunk contains an invalid event")
        timestamp = event.get("timestamp")
        if type(timestamp) is not int or not 0 < timestamp < 32_503_680_000_000:
            raise HTTPException(400, "Replay events need valid millisecond timestamps")
        if not isinstance(event.get("data"), dict):
            raise HTTPException(400, "Replay event data must be an object")
    stamps = [event["timestamp"] for event in events]
    if stamps != sorted(stamps):
        raise HTTPException(400, "Replay events must be ordered by timestamp")
    if stamps[-1] - stamps[0] > 2 * 60 * 60 * 1000:
        raise HTTPException(400, "Replay chunk exceeds the two-hour session limit")
    try:
        # Use the renderer's validator too, so unsafe/deep snapshots and impossible
        # viewport dimensions fail at capture instead of poisoning later playback.
        replay_data([envelope])
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from None
    return envelope


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or Settings()
    # Validate canonical origin at startup, rather than weakening checks on a malformed config.
    settings.public_url = origin_of(settings.public_url)
    engine = make_engine(settings)

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        clean_interrupted_files(engine, settings)
        if settings.seed_demo:
            seed_fixtures(engine, settings)
        async with anyio.create_task_group() as tasks:
            if settings.worker_enabled:
                tasks.start_soon(worker_loop, engine, settings, app.state.reviewer)
            yield
            tasks.cancel_scope.cancel()
        engine.dispose()

    app = FastAPI(
        title="Replay Jam",
        version=__version__,
        lifespan=lifespan,
        docs_url=None,
        redoc_url=None,
        telemetry={"tracing": False, "metrics": False, "logs": False, "auto_configure": False},
        max_body_size=settings.max_chunk_bytes,
    )
    app.state.settings = settings
    app.state.engine = engine
    app.state.reviewer = None
    app.state.capture_requests = deque()
    app.state.login_requests = deque()
    app.state.mutation_lock = anyio.Lock()
    admin = [Depends(require_admin)]

    @app.middleware("http")
    async def private_headers(request: Request, call_next):
        response = await call_next(request)
        if request.url.path.startswith("/api/"):
            response.headers["Cache-Control"] = "no-store"
        if request.url.path.startswith("/api/capture/"):
            with Session(engine) as db:
                try:
                    allowed_origin = _capture_origin(request, project_for(db))
                except HTTPException:
                    pass
                else:
                    # Preserve useful 4xx responses for the recorder on allowed sites.
                    response.headers.update(_cors(allowed_origin))
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Referrer-Policy"] = "no-referrer"
        return response

    @app.exception_handler(RequestValidationError)
    async def invalid_request(_request: Request, exc: RequestValidationError):
        return JSONResponse(
            {"detail": "Invalid request: " + "; ".join(error["msg"] for error in exc.errors())[:500]},
            status_code=422,
        )

    @app.exception_handler(ReplayFormatError)
    async def invalid_replay(_request: Request, exc: ReplayFormatError):
        return JSONResponse({"detail": str(exc)}, status_code=422)

    @app.get("/api/health")
    def health():
        return {"status": "ok", "version": __version__}

    @app.post("/api/login")
    def login(body: LoginBody, request: Request, response: Response):
        _rate_limit(app.state.login_requests, 20)
        if request.headers.get("origin") and not same_origin(request):
            raise HTTPException(403, "Login requires a same-origin request")
        if not settings.admin_token:
            raise HTTPException(503, "Set REPLAY_JAM_ADMIN_TOKEN before signing in")
        if not hmac.compare_digest(body.token.encode(), settings.admin_token.encode()):
            raise HTTPException(401, "Invalid dashboard token")
        response.set_cookie(
            COOKIE_NAME,
            session_cookie(settings.admin_token),
            httponly=True,
            secure=settings.public_url.startswith("https:"),
            samesite="strict",
            max_age=SESSION_SECONDS,
            path="/",
        )
        return {"ok": True}

    @app.post("/api/logout", dependencies=admin)
    def logout(response: Response):
        response.delete_cookie(COOKIE_NAME, path="/", httponly=True, samesite="strict")
        return {"ok": True}

    @app.get("/api/config", dependencies=admin)
    def get_config():
        with Session(engine) as db:
            return config_json(project_for(db), settings)

    @app.patch("/api/config", dependencies=admin)
    def patch_config(body: ConfigPatch):
        with Session(engine) as db:
            project = project_for(db)
            for key, value in body.model_dump(exclude_none=True).items():
                setattr(project, key, value)
            db.add(project)
            db.commit()
            return config_json(project, settings)

    @app.get("/api/sessions", dependencies=admin)
    def sessions():
        with Session(engine) as db:
            return {
                "sessions": [
                    session_json(db, row)
                    for row in db.exec(select(Recording).order_by(Recording.started_at.desc())).all()
                ]
            }

    @app.get("/api/sessions/{session_id}", dependencies=admin)
    def session_detail(session_id: str):
        with Session(engine) as db:
            recording = recording_for(db, session_id)
            job = db.exec(
                select(ReviewJob)
                .where(ReviewJob.session_id == session_id)
                .order_by(ReviewJob.created_at.desc())
            ).first()
            findings = db.exec(
                select(Finding).where(Finding.session_id == session_id).order_by(Finding.t_start_ms)
            ).all()
            return {
                **session_json(db, recording),
                "report": recording.report,
                "findings": [item.model_dump() for item in findings],
                "job": job_json(job),
                "timeline": recording.timeline,
            }

    @app.get("/api/sessions/{session_id}/events", dependencies=admin)
    def events(session_id: str):
        with Session(engine) as db:
            recording_for(db, session_id)
            return replay_data(load_envelopes(db, settings, session_id))

    @app.post("/api/sessions/{session_id}/finish", dependencies=admin)
    async def finish(session_id: str):
        async with app.state.mutation_lock:
            with Session(engine) as db:
                recording = recording_for(db, session_id)
                if recording.status == "recording":
                    refresh_timeline(db, settings, recording)
                    recording.status = "ready"
                    db.add(recording)
                    db.commit()
                return session_json(db, recording)

    @app.post("/api/sessions/{session_id}/analyze", dependencies=admin)
    async def analyze(session_id: str):
        if not settings.model_configured:
            raise HTTPException(503, "Set a provider API key on the server before running a review")
        async with app.state.mutation_lock:
            with Session(engine) as db:
                recording = recording_for(db, session_id)
                active = db.exec(
                    select(ReviewJob).where(
                        ReviewJob.session_id == session_id, ReviewJob.status.in_(["queued", "running"])
                    )
                ).first()
                if active:
                    raise HTTPException(409, "This session already has an active review")
                project = project_for(db)
                today = utcnow().replace(hour=0, minute=0, second=0, microsecond=0)
                count = db.exec(
                    select(func.count()).select_from(ReviewJob).where(ReviewJob.created_at >= today)
                ).one()
                if count >= project.daily_review_limit:
                    raise HTTPException(429, "The daily review limit has been reached")
                if recording.status == "recording":
                    refresh_timeline(db, settings, recording)
                job = ReviewJob(session_id=session_id)
                recording.status = "queued"
                recording.error = None
                db.add(job)
                db.add(recording)
                db.commit()
                return job_json(job)

    @app.post("/api/sessions/{session_id}/viewed", dependencies=admin)
    def viewed(session_id: str, body: ViewedBody):
        with Session(engine) as db:
            recording = recording_for(db, session_id)
            recording.viewed = body.viewed
            db.add(recording)
            db.commit()
            return session_json(db, recording)

    @app.delete("/api/sessions/{session_id}", dependencies=admin)
    async def delete_session(session_id: str):
        async with app.state.mutation_lock:
            with Session(engine) as db:
                erase_recording(db, settings, recording_for(db, session_id))
                db.commit()
        return {"deleted": True}

    @app.post("/api/demo/reset", dependencies=admin)
    async def reset_demo():
        async with app.state.mutation_lock:
            count = seed_fixtures(engine, settings, reset=True)
        return {"restored": count}

    @app.get("/api/findings", dependencies=admin)
    def findings():
        with Session(engine) as db:
            return {
                "findings": [
                    item.model_dump() for item in db.exec(select(Finding).order_by(Finding.id)).all()
                ]
            }

    @app.post("/api/findings/{finding_id}/feedback", dependencies=admin)
    def feedback(finding_id: str, body: FeedbackBody):
        with Session(engine) as db:
            finding = db.get(Finding, finding_id)
            if finding is None:
                raise HTTPException(404, "Finding not found")
            finding.human_verdict = body.verdict
            db.add(finding)
            db.commit()
            return finding.model_dump()

    @app.options("/api/capture/{session_id}")
    def capture_preflight(session_id: UUID, request: Request):
        with Session(engine) as db:
            origin = _capture_origin(request, project_for(db))
        if request.headers.get("access-control-request-method", "POST") != "POST":
            raise HTTPException(403, "Only capture POST requests are allowed")
        requested = {
            item.strip().lower()
            for item in request.headers.get("access-control-request-headers", "").split(",")
            if item.strip()
        }
        if requested - {"content-type", "x-replay-key"}:
            raise HTTPException(403, "Capture headers are not allowed")
        return Response(
            status_code=204,
            headers={
                **_cors(origin),
                "Access-Control-Allow-Methods": "POST",
                "Access-Control-Allow-Headers": "Content-Type, X-Replay-Key",
                "Access-Control-Max-Age": "600",
            },
        )

    @app.post("/api/capture/{session_id}")
    async def capture(session_id: UUID, request: Request, seq: Annotated[int, Query(ge=0, le=100_000)]):
        if settings.demo_mode:
            raise HTTPException(403, "The public demo does not accept recordings")
        with Session(engine) as db:
            project = project_for(db)
            origin = _capture_origin(request, project)
            if not hmac.compare_digest(
                request.headers.get("x-replay-key", "").encode(), project.capture_key.encode()
            ):
                raise HTTPException(401, "Invalid capture key")
        _rate_limit(app.state.capture_requests, settings.capture_requests_per_minute)
        if request.headers.get("content-encoding", "identity") != "identity":
            raise HTTPException(415, "Capture accepts uncompressed JSON")
        raw = await _body(request, settings.max_chunk_bytes)
        envelope = _validate_envelope(raw, seq, settings)
        digest = hashlib.sha256(raw).hexdigest()
        sid = str(session_id)
        async with app.state.mutation_lock:
            with Session(engine) as db:
                existing = db.get(Chunk, (sid, seq))
                if existing:
                    if not hmac.compare_digest(existing.sha256, digest):
                        raise HTTPException(409, "A different chunk already uses this sequence")
                    return JSONResponse({"stored": False, "duplicate": True}, headers=_cors(origin))
                recording = db.get(Recording, sid)
                if recording and recording.status != "recording":
                    raise HTTPException(409, "This recording has finished; start a new session")
                if recording is None:
                    count = db.exec(select(func.count()).select_from(Recording)).one()
                    if count >= settings.max_sessions:
                        raise HTTPException(429, "Stored session limit reached; delete old sessions first")
                    recording = Recording(id=sid)
                event_count = len(envelope["events"])
                if (
                    recording.byte_count + len(raw) > settings.max_session_bytes
                    or recording.event_count + event_count > settings.max_session_events
                ):
                    raise HTTPException(413, "The session has reached its capture limit")
                stamps = [int(event["timestamp"]) for event in envelope["events"]]
                previous = db.exec(
                    select(Chunk).where(Chunk.session_id == sid, Chunk.seq < seq).order_by(Chunk.seq.desc())
                ).first()
                following = db.exec(
                    select(Chunk).where(Chunk.session_id == sid, Chunk.seq > seq).order_by(Chunk.seq)
                ).first()
                for neighbor, before in ((previous, True), (following, False)):
                    if neighbor is None:
                        continue
                    neighbor_data = json.loads((settings.data_dir.resolve() / neighbor.path).read_text())
                    neighbor_times = [event["timestamp"] for event in neighbor_data["events"]]
                    if neighbor_times and (
                        max(neighbor_times) > min(stamps) if before else min(neighbor_times) < max(stamps)
                    ):
                        raise HTTPException(400, "Replay timestamps must follow chunk sequence order")
                first = min(stamps + ([recording.origin_ms] if recording.origin_ms else []))
                last = max(stamps + [recording.last_ms])
                if last - first > 2 * 60 * 60 * 1000:
                    raise HTTPException(413, "A session may not exceed two hours")
                meta = envelope["meta"]
                if seq == 0 or not recording.event_count:
                    recording.title = str(meta.get("title") or "Untitled session")[:300]
                    recording.url = sanitized_url(str(meta.get("url") or ""))
                    viewport = meta.get("viewport")
                    if not isinstance(viewport, dict):
                        viewport = next(
                            (event["data"] for event in envelope["events"] if event["type"] == 4), {}
                        )
                    recording.viewport = {
                        key: max(1, min(16384, int(viewport.get(key, fallback))))
                        if type(viewport.get(key, fallback)) in {int, float}
                        and math.isfinite(viewport.get(key, fallback))
                        else fallback
                        for key, fallback in (("width", 1280), ("height", 800))
                    }
                recording.origin_ms = first
                recording.last_ms = last
                recording.started_at = datetime.fromtimestamp(first / 1000, UTC)
                recording.received_at = utcnow()
                recording.duration_ms = last - first
                recording.active_ms = min(
                    recording.duration_ms, recording.active_ms + max(stamps) - min(stamps)
                )
                recording.event_count += event_count
                recording.byte_count += len(raw)
                path = put_chunk(settings, sid, seq, raw)
                db.add(recording)
                db.add(Chunk(session_id=sid, seq=seq, sha256=digest, size=len(raw), path=path))
                db.commit()
        return JSONResponse({"stored": True, "duplicate": False}, headers=_cors(origin))

    @app.get("/recorder.js")
    def recorder_script():
        if not settings.recorder_bundle.is_file():
            raise HTTPException(404, "Build the recorder package first")
        return FileResponse(
            settings.recorder_bundle,
            media_type="application/javascript",
            headers={"Access-Control-Allow-Origin": "*"},
        )

    @app.get("/{path:path}")
    def frontend(path: str):
        if path.startswith("api/"):
            raise HTTPException(404, "API endpoint not found")
        root = settings.web_dist.resolve()
        target = (root / path).resolve()
        if target.is_relative_to(root) and target.is_file():
            return FileResponse(target)
        index = root / "index.html"
        if index.is_file():
            return FileResponse(index)
        return JSONResponse({"detail": "Replay Jam API is running. Build web/ to serve the dashboard."})

    return app


app = create_app()
