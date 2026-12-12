from __future__ import annotations

import uuid

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.errors import bad_request, conflict, not_found
from app.models import Category, User


def get_owned_category(db: Session, user: User, category_id: uuid.UUID) -> Category:
    category = db.scalar(
        select(Category).where(Category.id == category_id, Category.user_id == user.id)
    )
    if category is None:
        raise not_found("Category")
    return category


def require_assignable(
    db: Session,
    user: User,
    category_id: uuid.UUID,
    tx_type: str,
    *,
    current_category_id: uuid.UUID | None = None,
) -> Category:
    """A category can be assigned if it belongs to the user, matches the transaction
    type, and is active. An inactive category may stay on a record that already uses it
    (so editing an old transaction does not force a re-categorisation)."""
    category = get_owned_category(db, user, category_id)
    if category.kind != tx_type:
        raise bad_request(
            f"Category '{category.name}' is for {category.kind}, not {tx_type}",
            code="category_type_mismatch",
        )
    if not category.is_active and category.id != current_category_id:
        raise bad_request(
            f"Category '{category.name}' is inactive", code="category_inactive"
        )
    return category


def ensure_unique_name(
    db: Session, user: User, kind: str, name: str, exclude_id: uuid.UUID | None = None
) -> None:
    query = select(Category.id).where(
        Category.user_id == user.id,
        Category.kind == kind,
        func.lower(Category.name) == name.strip().lower(),
    )
    if exclude_id is not None:
        query = query.where(Category.id != exclude_id)
    if db.scalar(query) is not None:
        raise conflict(f"You already have a {kind} category called '{name}'")
