"""Admin sign-in: short-lived tokens, and a limit on password guessing."""
import secrets
import threading
import time
from collections import defaultdict, deque
from typing import Optional

from fastapi import Header, HTTPException, Request

from backend import config

_tokens: dict = {}
_failures: dict = defaultdict(deque)
_lock = threading.Lock()
MAX_FAILURES, FAILURE_WINDOW = 8, 300


def login(username: str, password: str, client: str) -> str:
    now = time.time()
    with _lock:
        recent = _failures[client]
        while recent and now - recent[0] > FAILURE_WINDOW:
            recent.popleft()
        if len(recent) >= MAX_FAILURES:
            raise HTTPException(429, "Too many wrong passwords. Wait 5 minutes and try again.")
    ok = secrets.compare_digest(username.encode(), config.ADMIN_USERNAME.encode())
    ok &= secrets.compare_digest(password.encode(), config.ADMIN_PASSWORD.encode())
    with _lock:
        if not ok:
            _failures[client].append(now)
            raise HTTPException(401, "Wrong username or password.")
        _failures.pop(client, None)
        for token in [t for t, expiry in _tokens.items() if expiry < now]:
            del _tokens[token]
        token = secrets.token_hex(32)
        _tokens[token] = now + config.TOKEN_TTL_SECONDS
        return token


def logout(token: Optional[str]):
    with _lock:
        _tokens.pop(token, None)


def is_valid(token: Optional[str]) -> bool:
    with _lock:
        return bool(token) and _tokens.get(token, 0) > time.time()


def bearer(authorization: Optional[str]) -> Optional[str]:
    if authorization and authorization.startswith("Bearer "):
        return authorization[7:].strip()
    return None


def require_admin(authorization: Optional[str] = Header(None)) -> str:
    token = bearer(authorization)
    if not is_valid(token):
        raise HTTPException(401, "Sign in as an admin to do this.")
    return token


def require_admin_or_local(request: Request, authorization: Optional[str] = Header(None),
                           x_camera_key: Optional[str] = Header(None)):
    """Counts come from the camera program: with the camera key, or on this same computer."""
    if x_camera_key and config.CAMERA_KEY and secrets.compare_digest(
            x_camera_key.encode(), config.CAMERA_KEY.encode()):
        return
    # Online, a proxy can make strangers look local, so that shortcut is off there
    if not config.HOSTED and request.client and request.client.host in ("127.0.0.1", "::1"):
        return
    require_admin(authorization)
