"""Standalone settings. Provider credentials remain in the process environment."""

import os
from pathlib import Path
from urllib.parse import urlsplit

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="REPLAY_JAM_", extra="ignore")

    data_dir: Path = Path("./data")
    database_url: str = ""
    admin_token: str = ""
    environment: str = "production"
    dev_no_auth: bool = False
    public_url: str = "http://localhost:8000"
    model: str = "google-gla:gemini-3.8-flash"
    fixtures_dir: Path = Path("fixtures")
    renderer_dir: Path = Path("renderer")
    web_dist: Path = Path("web/dist")
    recorder_bundle: Path = Path("packages/recorder/dist/recorder.js")
    retention_days: int = 14
    daily_review_limit: int = 20
    max_chunk_bytes: int = 2 * 1024 * 1024
    max_session_bytes: int = 32 * 1024 * 1024
    max_events_per_chunk: int = 5000
    max_session_events: int = 100_000
    max_sessions: int = 5000
    capture_requests_per_minute: int = 300
    review_timeout_seconds: int = 180
    review_max_attempts: int = 3
    retry_delay_seconds: float = 10.0
    worker_poll_seconds: float = 1.0
    worker_enabled: bool = True
    seed_demo: bool = True
    demo_mode: bool = False

    @property
    def database(self) -> str:
        value = self.database_url or f"sqlite:///{self.data_dir.resolve() / 'replay-jam.db'}"
        if value.startswith(("postgres://", "postgresql://")):
            return "postgresql+psycopg://" + value.split("://", 1)[1]
        return value

    @property
    def auth_disabled(self) -> bool:
        return self.dev_no_auth and self.environment == "development"

    @property
    def model_configured(self) -> bool:
        provider = self.model.split(":", 1)[0]
        names = {
            "google-gla": ("GOOGLE_API_KEY", "GEMINI_API_KEY"),
            "google-vertex": ("GOOGLE_APPLICATION_CREDENTIALS",),
            "gateway/google": ("PYDANTIC_AI_GATEWAY_API_KEY",),
        }.get(provider, ())
        return any(os.environ.get(name) for name in names)


def origin_of(value: str) -> str:
    """Normalize an HTTP origin; never accept credentials, paths or opaque origins."""
    parsed = urlsplit(value)
    if parsed.scheme not in {"http", "https"} or not parsed.hostname or parsed.username or parsed.password:
        raise ValueError("An origin must be an http or https URL without credentials")
    if parsed.path not in {"", "/"} or parsed.query or parsed.fragment:
        raise ValueError("Use a site origin without a path, query or fragment")
    port = parsed.port
    host = parsed.hostname.lower()
    if ":" in host:
        host = f"[{host}]"
    if port and not (parsed.scheme == "http" and port == 80 or parsed.scheme == "https" and port == 443):
        host = f"{host}:{port}"
    return f"{parsed.scheme}://{host}"


def sanitized_url(value: str) -> str:
    try:
        parsed = urlsplit(value)
        origin = origin_of(f"{parsed.scheme}://{parsed.netloc}")
        return f"{origin}{parsed.path}"[:1000]
    except ValueError:
        return ""
