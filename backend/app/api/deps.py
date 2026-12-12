from __future__ import annotations

from datetime import UTC, datetime

from fastapi import Depends, Request
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.errors import AppError
from app.core.security import hash_token, tokens_match
from app.db.session import get_db
from app.models import User, UserSession

SAFE_METHODS = {"GET", "HEAD", "OPTIONS"}


def client_ip(request: Request) -> str:
    return request.client.host if request.client else "unknown"


def get_current_session(request: Request, db: Session = Depends(get_db)) -> UserSession:
    settings = get_settings()
    token = request.cookies.get(settings.session_cookie_name)
    if not token:
        raise AppError(401, "unauthorized", "Please sign in")
    session = db.scalar(select(UserSession).where(UserSession.token_hash == hash_token(token)))
    now = datetime.now(UTC)
    if session is None or session.revoked_at is not None or session.expires_at <= now:
        raise AppError(401, "unauthorized", "Your session has expired; please sign in again")
    return session


def get_current_user(
    session: UserSession = Depends(get_current_session), db: Session = Depends(get_db)
) -> User:
    user = db.get(User, session.user_id)
    if user is None or not user.is_active:
        raise AppError(401, "unauthorized", "Please sign in")
    return user


def verify_csrf(request: Request) -> None:
    """Double-submit CSRF check for state-changing requests made with the session cookie."""
    if request.method in SAFE_METHODS:
        return
    settings = get_settings()
    cookie = request.cookies.get(settings.csrf_cookie_name)
    header = request.headers.get("X-CSRF-Token")
    if not tokens_match(cookie, header):
        raise AppError(403, "csrf_failed", "Missing or invalid CSRF token")


def authenticated_user(
    _: None = Depends(verify_csrf), user: User = Depends(get_current_user)
) -> User:
    """Dependency for every user-scoped route: session + CSRF on writes."""
    return user
