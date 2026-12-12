from __future__ import annotations

import uuid
from typing import Literal

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import authenticated_user
from app.db.session import get_db
from app.models import Category, User
from app.schemas import CategoryIn, CategoryOut, CategoryUpdate
from app.services import audit
from app.services.categories import ensure_unique_name, get_owned_category

router = APIRouter(prefix="/categories", tags=["categories"])


@router.get("", response_model=list[CategoryOut])
def list_categories(
    kind: Literal["income", "expense"] | None = None,
    include_inactive: bool = Query(default=True),
    user: User = Depends(authenticated_user),
    db: Session = Depends(get_db),
) -> list[Category]:
    query = select(Category).where(Category.user_id == user.id)
    if kind:
        query = query.where(Category.kind == kind)
    if not include_inactive:
        query = query.where(Category.is_active.is_(True))
    return list(db.scalars(query.order_by(Category.kind, Category.is_active.desc(), Category.name)))


@router.post("", response_model=CategoryOut, status_code=status.HTTP_201_CREATED)
def create_category(
    payload: CategoryIn, user: User = Depends(authenticated_user), db: Session = Depends(get_db)
) -> Category:
    ensure_unique_name(db, user, payload.kind, payload.name)
    category = Category(
        user_id=user.id,
        name=payload.name.strip(),
        kind=payload.kind,
        color=payload.color,
        icon=payload.icon,
    )
    db.add(category)
    db.flush()
    audit.record(db, user_id=user.id, action="category.create", entity_type="category",
                 entity_id=category.id)
    db.commit()
    return category


@router.patch("/{category_id}", response_model=CategoryOut)
def update_category(
    category_id: uuid.UUID,
    payload: CategoryUpdate,
    user: User = Depends(authenticated_user),
    db: Session = Depends(get_db),
) -> Category:
    """Rename, recolour, deactivate or reactivate. Categories are never hard-deleted,
    so historical transactions keep their category."""
    category = get_owned_category(db, user, category_id)
    changes = payload.model_dump(exclude_unset=True)
    if changes.get("name"):
        ensure_unique_name(db, user, category.kind, changes["name"], exclude_id=category.id)
        category.name = changes["name"].strip()
    if "color" in changes:
        category.color = changes["color"]
    if "icon" in changes:
        category.icon = changes["icon"]
    if changes.get("is_active") is not None:
        category.is_active = changes["is_active"]
    audit.record(db, user_id=user.id, action="category.update", entity_type="category",
                 entity_id=category.id, metadata={"fields": sorted(changes)})
    db.commit()
    db.refresh(category)
    return category
