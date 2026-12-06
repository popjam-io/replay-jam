"""A signed HttpOnly dashboard session and independent write-only capture keys."""

import hashlib
import hmac
import secrets
import time
from urllib.parse import urlsplit

from fastapi import HTTPException, Request

from replay_jam.config import origin_of

COOKIE_NAME = "replay_jam_session"
SESSION_SECONDS = 7 * 24 * 60 * 60


def session_cookie(secret: str) -> str:
    payload = f"{int(time.time())}.{secrets.token_urlsafe(24)}"
    signature = hmac.new(secret.encode(), payload.encode(), hashlib.sha256).hexdigest()
    return f"{payload}.{signature}"


def valid_cookie(value: str, secret: str) -> bool:
    try:
        payload, signature = value.rsplit(".", 1)
        issued = int(payload.split(".", 1)[0])
        if not 0 <= time.time() - issued <= SESSION_SECONDS:
            return False
        expected = hmac.new(secret.encode(), payload.encode(), hashlib.sha256).hexdigest()
        return hmac.compare_digest(signature, expected)
    except (ValueError, TypeError, OverflowError):
        return False


def same_origin(request: Request) -> bool:
    expected = origin_of(request.app.state.settings.public_url)
    try:
        value = request.headers.get("origin")
        if not value:
            referer = request.headers.get("referer", "")
            parsed = urlsplit(referer)
            value = f"{parsed.scheme}://{parsed.netloc}"
        return origin_of(value) == expected
    except ValueError:
        return False


def require_admin(request: Request) -> None:
    settings = request.app.state.settings
    if settings.auth_disabled:
        return
    token = settings.admin_token
    if not token:
        raise HTTPException(503, "Set REPLAY_JAM_ADMIN_TOKEN before using the dashboard")
    authorization = request.headers.get("authorization", "")
    if authorization.startswith("Bearer "):
        if hmac.compare_digest(authorization[7:].encode(), token.encode()):
            return
        raise HTTPException(401, "Invalid dashboard token")
    if not valid_cookie(request.cookies.get(COOKIE_NAME, ""), token):
        raise HTTPException(401, "Sign in to open the dashboard")
    if request.method not in {"GET", "HEAD", "OPTIONS"} and not same_origin(request):
        raise HTTPException(403, "Dashboard changes require a same-origin request")
