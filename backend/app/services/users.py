from __future__ import annotations

from datetime import UTC, datetime, timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.errors import AppError, conflict
from app.core.security import hash_password, hash_token, new_token, verify_password
from app.models import Budget, Category, RecurringRule, Transaction, User, UserSession

DEFAULT_CATEGORIES: list[tuple[str, str, str, str]] = [
    # (name, kind, color, icon)
    ("Food and groceries", "expense", "#16a34a", "shopping-cart"),
    ("Transport", "expense", "#0891b2", "bus"),
    ("Housing", "expense", "#7c3aed", "home"),
    ("Utilities", "expense", "#ca8a04", "zap"),
    ("Shopping", "expense", "#db2777", "shopping-bag"),
    ("Health and personal care", "expense", "#dc2626", "heart-pulse"),
    ("Education", "expense", "#2563eb", "graduation-cap"),
    ("Entertainment", "expense", "#ea580c", "film"),
    ("Subscriptions", "expense", "#4f46e5", "repeat"),
    ("Other expenses", "expense", "#64748b", "circle-ellipsis"),
    ("Salary", "income", "#059669", "briefcase"),
    ("Freelance income", "income", "#0d9488", "laptop"),
    ("Business income", "income", "#65a30d", "store"),
    ("Gifts", "income", "#e11d48", "gift"),
    ("Other income", "income", "#475569", "plus-circle"),
]


def find_user_by_email(db: Session, email: str) -> User | None:
    return db.scalar(select(User).where(func.lower(User.email) == email.strip().lower()))


def ensure_default_categories(db: Session, user: User) -> int:
    """Create any missing default categories. Idempotent (matched by kind + name)."""
    existing = {
        (kind, name.lower())
        for kind, name in db.execute(
            select(Category.kind, Category.name).where(Category.user_id == user.id)
        )
    }
    created = 0
    for name, kind, color, icon in DEFAULT_CATEGORIES:
        if (kind, name.lower()) in existing:
            continue
        db.add(
            Category(
                user_id=user.id, name=name, kind=kind, color=color, icon=icon, is_default=True
            )
        )
        created += 1
    return created


def register_user(db: Session, email: str, password: str, display_name: str | None) -> User:
    settings = get_settings()
    if find_user_by_email(db, email) is not None:
        raise conflict("An account with this email already exists")
    user = User(
        email=email.strip().lower(),
        password_hash=hash_password(password),
        display_name=display_name,
        base_currency=settings.default_currency,
        timezone=settings.default_timezone,
    )
    db.add(user)
    db.flush()
    ensure_default_categories(db, user)
    return user


def authenticate(db: Session, email: str, password: str) -> User:
    user = find_user_by_email(db, email)
    ok = verify_password(password, user.password_hash if user else None)
    if not ok or user is None or not user.is_active:
        raise AppError(401, "invalid_credentials", "Email or password is incorrect")
    return user


def create_session(db: Session, user: User) -> tuple[str, UserSession]:
    settings = get_settings()
    token = new_token()
    now = datetime.now(UTC)
    session = UserSession(
        user_id=user.id,
        token_hash=hash_token(token),
        created_at=now,
        expires_at=now + timedelta(minutes=settings.session_ttl_minutes),
    )
    db.add(session)
    return token, session


def user_has_financial_data(db: Session, user: User) -> bool:
    """True once any amount has been recorded in the base currency."""
    for model in (Transaction, RecurringRule, Budget):
        if db.scalar(select(model.id).where(model.user_id == user.id).limit(1)) is not None:
            return True
    return False
