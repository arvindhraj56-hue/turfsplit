from __future__ import annotations

import hashlib
import hmac
import secrets
import threading
import time
from collections import deque
from datetime import datetime, timedelta, timezone

from fastapi import Depends, HTTPException, Request, Response, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from .config import settings
from .db import get_db
from .models import StaffSession, StaffUser

SESSION_COOKIE_NAME = "turfsplit_session"


def _ensure_utc(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    digest = hashlib.scrypt(password.encode("utf-8"), salt=salt, n=2**14, r=8, p=1, dklen=32)
    return f"scrypt${salt.hex()}${digest.hex()}"


def verify_password(password: str, stored_hash: str) -> bool:
    parts = stored_hash.split("$")
    if len(parts) != 3 or parts[0] != "scrypt":
        return False
    try:
        salt = bytes.fromhex(parts[1])
        expected = bytes.fromhex(parts[2])
    except ValueError:
        return False
    candidate = hashlib.scrypt(password.encode("utf-8"), salt=salt, n=2**14, r=8, p=1, dklen=32)
    return hmac.compare_digest(candidate, expected)


def new_opaque_token() -> str:
    return secrets.token_urlsafe(32)


def hash_token(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def client_ip(request: Request) -> str:
    if request.client and request.client.host:
        return request.client.host
    return "unknown"


class SlidingWindowLimiter:
    def __init__(self, window_seconds: float = 60.0) -> None:
        self.window_seconds = window_seconds
        self._hits: dict[str, deque[float]] = {}
        self._lock = threading.Lock()

    def check(self, key: str, max_hits: int) -> None:
        now = time.monotonic()
        cutoff = now - self.window_seconds
        with self._lock:
            bucket = self._hits.setdefault(key, deque())
            while bucket and bucket[0] <= cutoff:
                bucket.popleft()
            if len(bucket) >= max_hits:
                raise HTTPException(
                    status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                    detail="Too many requests. Please wait a moment and try again.",
                )
            bucket.append(now)

    def reset(self) -> None:
        with self._lock:
            self._hits.clear()


rate_limiter = SlidingWindowLimiter(window_seconds=60.0)


def check_origin(request: Request) -> None:
    """Block cross-site cookie-authenticated mutations."""
    origin = request.headers.get("origin")
    if not origin:
        return
    normalized = origin.rstrip("/")
    if normalized not in settings.allowed_origins:
        # Also allow same-host requests (useful in production reverse proxies / test clients)
        host = request.headers.get("host")
        if not host or (normalized != f"http://{host}" and normalized != f"https://{host}"):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Cross-origin request rejected.",
            )


def create_session(db: Session, user: StaffUser, response: Response) -> StaffSession:
    token = new_opaque_token()
    expires_at = datetime.now(timezone.utc) + timedelta(hours=settings.session_ttl_hours)
    session = StaffSession(
        user_id=user.id,
        token_hash=hash_token(token),
        expires_at=expires_at,
    )
    db.add(session)
    db.commit()
    db.refresh(session)
    samesite = settings.cookie_samesite if settings.cookie_samesite in {"lax", "strict", "none"} else "lax"
    secure = settings.cookie_secure or samesite == "none"
    response.set_cookie(
        key=SESSION_COOKIE_NAME,
        value=token,
        httponly=True,
        secure=secure,
        samesite=samesite,
        max_age=settings.session_ttl_hours * 3600,
        path="/",
    )
    return session


def clear_session(db: Session, request: Request, response: Response) -> None:
    token = request.cookies.get(SESSION_COOKIE_NAME)
    if token:
        token_h = hash_token(token)
        existing = db.scalar(select(StaffSession).where(StaffSession.token_hash == token_h))
        if existing:
            db.delete(existing)
            db.commit()
    samesite = settings.cookie_samesite if settings.cookie_samesite in {"lax", "strict", "none"} else "lax"
    secure = settings.cookie_secure or samesite == "none"
    response.delete_cookie(key=SESSION_COOKIE_NAME, path="/", samesite=samesite, secure=secure)


def get_current_staff(request: Request, db: Session = Depends(get_db)) -> StaffUser:
    token = request.cookies.get(SESSION_COOKIE_NAME)
    if not token:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Sign in required.")
    token_h = hash_token(token)
    session = db.scalar(select(StaffSession).where(StaffSession.token_hash == token_h))
    if not session:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Session expired. Please sign in again.")
    if _ensure_utc(session.expires_at) <= datetime.now(timezone.utc):
        db.delete(session)
        db.commit()
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Session expired. Please sign in again.")
    user = db.get(StaffUser, session.user_id)
    if not user or not user.is_active:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Account disabled.")
    return user


def require_manager(request: Request, user: StaffUser = Depends(get_current_staff)) -> StaffUser:
    if request.method in {"POST", "PUT", "PATCH", "DELETE"}:
        check_origin(request)
    if user.role != "manager":
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Manager permission required.")
    return user


def require_staff(request: Request, user: StaffUser = Depends(get_current_staff)) -> StaffUser:
    if request.method in {"POST", "PUT", "PATCH", "DELETE"}:
        check_origin(request)
    if user.role not in {"manager", "groundsman"}:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Staff permission required.")
    return user
