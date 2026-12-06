"""Private API and real capture/storage behavior. No model calls."""

from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlmodel import Session, select

from replay_jam.app import create_app
from replay_jam.config import Settings
from replay_jam.models import Chunk

ADMIN_TOKEN = "test-administrator-secret-with-enough-entropy"
ORIGIN = "http://localhost:3000"


def envelope(seq=0, stamp=1_800_000_000_000):
    return {
        "version": 1,
        "meta": {
            "seq": seq,
            "firstTimestamp": stamp,
            "lastTimestamp": stamp + 100,
            "url": f"{ORIGIN}/checkout?email=private@example.com#secret",
            "title": "Test checkout",
        },
        "events": [
            {
                "type": 4,
                "timestamp": stamp,
                "data": {"width": 1280, "height": 800, "href": f"{ORIGIN}/checkout"},
            },
            {
                "type": 2,
                "timestamp": stamp + 1,
                "data": {
                    "node": {
                        "type": 0,
                        "id": 1,
                        "childNodes": [
                            {
                                "type": 2,
                                "id": 2,
                                "tagName": "html",
                                "attributes": {},
                                "childNodes": [
                                    {
                                        "type": 2,
                                        "id": 3,
                                        "tagName": "body",
                                        "attributes": {},
                                        "childNodes": [],
                                    }
                                ],
                            }
                        ],
                    },
                    "initialOffset": {"top": 0, "left": 0},
                },
            },
            {"type": 3, "timestamp": stamp + 100, "data": {"source": 3, "id": 3, "x": 0, "y": 10}},
        ],
    }


@pytest.fixture
def configured(tmp_path):
    settings = Settings(
        data_dir=tmp_path / "data",
        admin_token=ADMIN_TOKEN,
        public_url="http://testserver",
        seed_demo=False,
        worker_enabled=False,
    )
    app = create_app(settings)
    with TestClient(app) as client:
        client.headers["Authorization"] = f"Bearer {ADMIN_TOKEN}"
        assert client.patch("/api/config", json={"allowed_origins": [ORIGIN]}).status_code == 200
        key = client.get("/api/config").json()["project"]["capture_key"]
        yield client, app, key


def capture(client, key, session_id=None, data=None, seq=0, origin=ORIGIN):
    session_id = session_id or str(uuid4())
    response = client.post(
        f"/api/capture/{session_id}?seq={seq}",
        json=data or envelope(seq),
        headers={"X-Replay-Key": key, "Origin": origin},
    )
    return session_id, response


def test_private_auth_and_no_secret_leaks(configured):
    client, app, key = configured
    client.headers.pop("Authorization")
    assert client.get("/api/health").status_code == 200
    for path in ("/api/config", "/api/sessions", "/api/findings"):
        response = client.get(path)
        assert response.status_code == 401
        assert key not in response.text
        assert response.headers["cache-control"] == "no-store"
    client.headers["Authorization"] = f"Bearer {key}"
    assert client.get("/api/sessions").status_code == 401
    client.headers["Authorization"] = "Bearer wrong"
    assert client.get("/api/config").status_code == 401
    assert client.post("/api/login", json={"token": "wrong"}).status_code == 401
    client.headers.pop("Authorization")
    response = client.post("/api/login", json={"token": ADMIN_TOKEN}, headers={"Origin": "http://testserver"})
    assert response.status_code == 200
    cookie = response.headers["set-cookie"]
    assert "HttpOnly" in cookie and "SameSite=strict" in cookie
    assert ADMIN_TOKEN not in cookie
    assert client.get("/api/config").status_code == 200
    response = client.patch("/api/config", json={"name": "csrf"}, headers={"Origin": "https://evil.example"})
    assert response.status_code == 403
    assert client.patch("/api/config", json={"name": "missing-origin"}).status_code == 403
    assert (
        client.patch(
            "/api/config", json={"name": "My project"}, headers={"Origin": "http://testserver"}
        ).status_code
        == 200
    )
    assert client.post("/api/logout", headers={"Origin": "http://testserver"}).status_code == 200
    assert client.get("/api/config").status_code == 401


def test_oversized_cookie_timestamp_is_unauthorized(configured):
    client, _app, _key = configured
    client.headers.pop("Authorization")
    client.cookies.set("replay_jam_session", f"{'9' * 400}.nonce.signature")
    assert client.get("/api/config").status_code == 401


def test_capture_origin_key_and_preflight(configured):
    client, _app, key = configured
    assert capture(client, key, origin="https://evil.example")[1].status_code == 403
    assert capture(client, "wrong")[1].status_code == 401
    sid = str(uuid4())
    assert (
        client.post(f"/api/capture/{sid}?seq=0", json=envelope(), headers={"X-Replay-Key": key}).status_code
        == 403
    )
    response = client.options(
        f"/api/capture/{sid}",
        headers={
            "Origin": ORIGIN,
            "Access-Control-Request-Method": "POST",
            "Access-Control-Request-Headers": "x-replay-key, content-type",
        },
    )
    assert response.status_code == 204
    assert response.headers["access-control-allow-origin"] == ORIGIN
    assert "access-control-allow-credentials" not in response.headers
    assert (
        client.options(
            f"/api/capture/{sid}",
            headers={"Origin": ORIGIN, "Access-Control-Request-Headers": "authorization"},
        ).status_code
        == 403
    )


def test_capture_idempotency_private_bytes_and_finish(configured):
    client, app, key = configured
    sid, response = capture(client, key)
    assert response.status_code == 200, response.text
    assert response.json() == {"stored": True, "duplicate": False}
    assert capture(client, key, sid)[1].json()["duplicate"] is True
    changed = envelope()
    changed["meta"]["title"] = "Changed bytes"
    assert capture(client, key, sid, changed)[1].status_code == 409
    detail = client.get(f"/api/sessions/{sid}").json()
    assert detail["url"] == f"{ORIGIN}/checkout"
    assert detail["event_count"] == 3
    assert "email" not in detail["url"]
    with Session(app.state.engine) as db:
        chunks = db.exec(select(Chunk)).all()
        assert len(chunks) == 1
        target = app.state.settings.data_dir / chunks[0].path
        assert target.exists() and target.stat().st_mode & 0o777 == 0o600
    result = client.get(f"/api/sessions/{sid}/events").json()
    assert len(result["events"]) == 3
    assert result["origin_ms"] == envelope()["events"][0]["timestamp"]
    assert client.post(f"/api/sessions/{sid}/finish").json()["status"] == "ready"
    assert capture(client, key, sid)[1].json()["duplicate"] is True
    assert capture(client, key, sid, envelope(1), seq=1)[1].status_code == 409
    assert client.post(f"/api/sessions/{sid}/viewed", json={"viewed": True}).json()["viewed"] is True
    assert client.delete(f"/api/sessions/{sid}").status_code == 200
    assert client.get(f"/api/sessions/{sid}/events").status_code == 404
    assert not target.exists()


def test_capture_limits_and_malformed_payloads(configured):
    client, app, key = configured
    sid = str(uuid4())
    assert capture(client, key, sid, envelope(1))[1].status_code == 400
    invalid = envelope()
    invalid["events"][1]["data"]["node"]["childNodes"][0]["id"] = 1
    assert capture(client, key, sid, invalid)[1].status_code == 400
    invalid = envelope()
    invalid["events"][0]["data"]["width"] = 100000
    assert capture(client, key, sid, invalid)[1].status_code == 400
    invalid = envelope()
    invalid["events"][0]["timestamp"] = "yesterday"
    assert capture(client, key, sid, invalid)[1].status_code == 400
    app.state.settings.max_chunk_bytes = 40
    assert capture(client, key, sid)[1].status_code == 413
    app.state.settings.max_chunk_bytes = 2 * 1024 * 1024
    app.state.settings.max_session_events = 2
    assert capture(client, key, sid)[1].status_code == 413
    app.state.settings.max_session_events = 100000
    app.state.settings.capture_requests_per_minute = 1
    assert capture(client, key, sid)[1].status_code == 429


def test_missing_chunks_drop_increments_until_snapshot(configured):
    client, _app, key = configured
    sid, response = capture(client, key)
    assert response.status_code == 200
    later = envelope(2, 1_800_000_001_000)
    later["events"] = [
        {"type": 3, "timestamp": 1_800_000_000_900, "data": {"source": 3, "id": 3, "x": 0, "y": 20}},
        *later["events"],
    ]
    assert capture(client, key, sid, later, seq=2)[1].status_code == 200
    result = client.get(f"/api/sessions/{sid}/events").json()
    assert len(result["events"]) == 6
    assert not any(event["timestamp"] == 1_800_000_000_900 for event in result["events"])
    assert result["gaps"][0]["to_ms"] == 1000


def test_no_automatic_model_calls_and_explicit_analyze(configured, monkeypatch):
    client, _app, key = configured
    monkeypatch.delenv("GOOGLE_API_KEY", raising=False)
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    sid, _ = capture(client, key)
    assert client.get("/api/config").json()["model_configured"] is False
    assert client.post(f"/api/sessions/{sid}/analyze").status_code == 503
    assert client.get(f"/api/sessions/{sid}").json()["job"] is None
    monkeypatch.setenv("GOOGLE_API_KEY", "test-provider-key")
    response = client.post(f"/api/sessions/{sid}/analyze")
    assert response.status_code == 200
    assert response.json()["status"] == "queued"
    assert client.post(f"/api/sessions/{sid}/analyze").status_code == 409
    assert "test-provider-key" not in client.get("/api/config").text


def test_origin_validation_and_config_allowlist(configured):
    client, _app, _key = configured
    for origin in ("*", "null", "https://example.com/a", "https://user:pass@example.com", "file:///tmp/site"):
        assert client.patch("/api/config", json={"allowed_origins": [origin]}).status_code == 422
    assert client.patch("/api/config", json={"admin_token": "new"}).status_code == 422
    assert client.patch("/api/config", json={"retention_days": 0}).status_code == 422


def test_disabled_auth_requires_explicit_development(tmp_path):
    settings = Settings(
        data_dir=tmp_path,
        admin_token="",
        dev_no_auth=True,
        environment="production",
        seed_demo=False,
        worker_enabled=False,
    )
    with TestClient(create_app(settings)) as client:
        assert client.get("/api/config").status_code == 503
    settings.environment = "development"
    with TestClient(create_app(settings)) as client:
        assert client.get("/api/config").status_code == 200


def test_demo_reset_keeps_real_sessions(configured):
    client, app, key = configured
    sid, _ = capture(client, key)
    app.state.settings.fixtures_dir = Path(__file__).parents[1] / "fixtures"
    response = client.post("/api/demo/reset")
    assert response.status_code == 200
    assert response.json()["restored"] >= 1
    rows = client.get("/api/sessions").json()["sessions"]
    assert any(row["id"] == sid and not row["is_demo"] for row in rows)
    demo = next(row for row in rows if row["is_demo"])
    detail = client.get(f"/api/sessions/{demo['id']}").json()
    assert detail["report"]["is_demo"] is True
    assert detail["job"] is None
    client.post("/api/demo/reset")
    assert len(client.get("/api/sessions").json()["sessions"]) == len(rows)


def test_concurrent_retries_and_review_admission_are_idempotent(configured, monkeypatch):
    client, app, key = configured
    sid = str(uuid4())
    with ThreadPoolExecutor(max_workers=8) as pool:
        responses = list(pool.map(lambda _index: capture(client, key, sid)[1], range(8)))
    assert all(response.status_code == 200 for response in responses)
    assert sum(response.json()["stored"] for response in responses) == 1
    assert client.get(f"/api/sessions/{sid}").json()["event_count"] == 3
    monkeypatch.setenv("GOOGLE_API_KEY", "fake-model-key")
    with ThreadPoolExecutor(max_workers=8) as pool:
        responses = list(pool.map(lambda _index: client.post(f"/api/sessions/{sid}/analyze"), range(8)))
    assert sum(response.status_code == 200 for response in responses) == 1
    assert sum(response.status_code == 409 for response in responses) == 7


def test_out_of_order_uploads_allow_ordered_clocks_but_reject_backwards_time(configured):
    client, _app, key = configured
    sid, response = capture(client, key, data=envelope(1, 1_800_000_001_000), seq=1)
    assert response.status_code == 200
    assert capture(client, key, sid, envelope(0, 1_800_000_000_000), seq=0)[1].status_code == 200
    assert capture(client, key, sid, envelope(2, 1_800_000_000_500), seq=2)[1].status_code == 400
    assert len(client.get(f"/api/sessions/{sid}/events").json()["events"]) == 6


def test_model_configuration_only_advertises_shipped_providers(monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "configured-but-provider-not-installed")
    assert not Settings(model="openai:gpt-example").model_configured
    monkeypatch.setenv("PYDANTIC_AI_GATEWAY_API_KEY", "gateway-test-key")
    assert Settings(model="gateway/google:gemini-3.8-flash").model_configured
    monkeypatch.delenv("GOOGLE_API_KEY", raising=False)
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    assert not Settings(model="google-gla:gemini-3.8-flash").model_configured
