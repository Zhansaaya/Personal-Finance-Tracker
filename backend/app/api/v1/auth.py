from __future__ import annotations

from datetime import UTC, datetime

from fastapi import APIRouter, Depends, Request, Response, status
from sqlalchemy.orm import Session

from app.api.deps import authenticated_user, client_ip, get_current_session, verify_csrf
from app.core.config import get_settings
from app.core.errors import AppError, bad_request
from app.core.ratelimit import RateLimiter
from app.core.security import new_token
from app.db.session import get_db
from app.models import User, UserSession
from app.schemas import LoginIn, RegisterIn, SessionOut, UserOut, UserPreferencesUpdate
from app.services import audit, users

router = APIRouter(tags=["auth"])

_settings = get_settings()
login_limiter = RateLimiter(
    _settings.auth_rate_limit_attempts, _settings.auth_rate_limit_window_seconds
)
register_limiter = RateLimiter(
    _settings.auth_rate_limit_attempts, _settings.auth_rate_limit_window_seconds
)


def _limit(limiter: RateLimiter, key: str) -> None:
    retry_after = limiter.hit(key)
    if retry_after is not None:
        raise AppError(
            429,
            "rate_limited",
            "Too many attempts. Please wait and try again.",
            headers={"Retry-After": str(int(retry_after))},
        )


def _set_session_cookies(response: Response, token: str, session: UserSession) -> str:
    settings = get_settings()
    csrf = new_token()
    max_age = int((session.expires_at - datetime.now(UTC)).total_seconds())
    response.set_cookie(
        settings.session_cookie_name,
        token,
        max_age=max_age,
        httponly=True,
        secure=settings.cookie_secure,
        samesite="lax",
        path="/",
    )
    response.set_cookie(
        settings.csrf_cookie_name,
        csrf,
        max_age=max_age,
        httponly=False,  # the SPA must read it and echo it in X-CSRF-Token
        secure=settings.cookie_secure,
        samesite="lax",
        path="/",
    )
    return csrf


def _clear_cookies(response: Response) -> None:
    settings = get_settings()
    response.delete_cookie(settings.session_cookie_name, path="/")
    response.delete_cookie(settings.csrf_cookie_name, path="/")


@router.post("/auth/register", response_model=SessionOut, status_code=status.HTTP_201_CREATED)
def register(
    payload: RegisterIn, request: Request, response: Response, db: Session = Depends(get_db)
) -> SessionOut:
    _limit(register_limiter, client_ip(request))
    user = users.register_user(db, payload.email, payload.password, payload.display_name)
    token, session = users.create_session(db, user)
    audit.record(db, user_id=user.id, action="user.register", ip_address=client_ip(request))
    db.commit()
    csrf = _set_session_cookies(response, token, session)
    return SessionOut(
        user=UserOut.model_validate(user), csrf_token=csrf, expires_at=session.expires_at
    )


@router.post("/auth/login", response_model=SessionOut)
def login(
    payload: LoginIn, request: Request, response: Response, db: Session = Depends(get_db)
) -> SessionOut:
    _limit(login_limiter, f"{client_ip(request)}|{payload.email.lower()}")
    try:
        user = users.authenticate(db, payload.email, payload.password)
    except AppError:
        audit.record(
            db, user_id=None, action="auth.login_failed", ip_address=client_ip(request)
        )
        db.commit()
        raise
    token, session = users.create_session(db, user)
    audit.record(db, user_id=user.id, action="auth.login", ip_address=client_ip(request))
    db.commit()
    csrf = _set_session_cookies(response, token, session)
    return SessionOut(
        user=UserOut.model_validate(user), csrf_token=csrf, expires_at=session.expires_at
    )


@router.post("/auth/logout", status_code=status.HTTP_204_NO_CONTENT)
def logout(
    request: Request,
    _: None = Depends(verify_csrf),
    session: UserSession = Depends(get_current_session),
    db: Session = Depends(get_db),
) -> Response:
    session.revoked_at = datetime.now(UTC)
    audit.record(db, user_id=session.user_id, action="auth.logout", ip_address=client_ip(request))
    db.commit()
    response = Response(status_code=status.HTTP_204_NO_CONTENT)
    _clear_cookies(response)
    return response


@router.get("/auth/session", response_model=SessionOut)
def current_session(
    request: Request,
    session: UserSession = Depends(get_current_session),
    user: User = Depends(authenticated_user),
) -> SessionOut:
    csrf = request.cookies.get(get_settings().csrf_cookie_name) or ""
    return SessionOut(
        user=UserOut.model_validate(user), csrf_token=csrf, expires_at=session.expires_at
    )


@router.get("/users/me", response_model=UserOut)
def me(user: User = Depends(authenticated_user)) -> User:
    return user


@router.patch("/users/me", response_model=UserOut)
def update_preferences(
    payload: UserPreferencesUpdate,
    user: User = Depends(authenticated_user),
    db: Session = Depends(get_db),
) -> User:
    changes = payload.model_dump(exclude_unset=True)
    if "base_currency" in changes and changes["base_currency"] != user.base_currency:
        if users.user_has_financial_data(db, user):
            raise bad_request(
                "The base currency can only be changed before any transactions, budgets or "
                "recurring rules exist, because amounts are never converted without an "
                "exchange-rate source.",
                code="currency_locked",
            )
    for field, value in changes.items():
        if value is not None or field == "display_name":
            setattr(user, field, value)
    audit.record(db, user_id=user.id, action="user.update_preferences",
                 metadata={"fields": sorted(changes)})
    db.commit()
    db.refresh(user)
    return user
