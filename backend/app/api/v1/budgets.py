from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, Query, Response, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import authenticated_user
from app.core.errors import bad_request, conflict, not_found
from app.db.session import get_db
from app.models import Budget, User
from app.schemas import (
    MONTH_PATTERN,
    BudgetCopyIn,
    BudgetIn,
    BudgetReportOut,
    BudgetStatusOut,
    BudgetUpdate,
)
from app.services import audit, reports
from app.services.budgets import parse_month
from app.services.categories import require_assignable

router = APIRouter(prefix="/budgets", tags=["budgets"])


def _owned(db: Session, user: User, budget_id: uuid.UUID) -> Budget:
    budget = db.scalar(select(Budget).where(Budget.id == budget_id, Budget.user_id == user.id))
    if budget is None:
        raise not_found("Budget")
    return budget


def _status_of(db: Session, user: User, budget: Budget) -> BudgetStatusOut:
    report = reports.budget_report(db, user, budget.month)
    candidates = [report["overall"], *report["categories"]]
    item = next(b for b in candidates if b and b["id"] == budget.id)
    return BudgetStatusOut.model_validate(item)


@router.get("", response_model=BudgetReportOut)
def month_budgets(
    month: str = Query(..., pattern=MONTH_PATTERN, examples=["2026-10"]),
    user: User = Depends(authenticated_user),
    db: Session = Depends(get_db),
) -> BudgetReportOut:
    return BudgetReportOut.model_validate(reports.budget_report(db, user, parse_month(month)))


@router.post("", response_model=BudgetStatusOut, status_code=status.HTTP_201_CREATED)
def create_budget(
    payload: BudgetIn, user: User = Depends(authenticated_user), db: Session = Depends(get_db)
) -> BudgetStatusOut:
    month = parse_month(payload.month)
    if payload.category_id is not None:
        require_assignable(db, user, payload.category_id, "expense")
    exists = db.scalar(
        select(Budget.id).where(
            Budget.user_id == user.id,
            Budget.month == month,
            Budget.category_id.is_(None)
            if payload.category_id is None
            else Budget.category_id == payload.category_id,
        )
    )
    if exists is not None:
        raise conflict("A budget for this month and category already exists; edit it instead")
    budget = Budget(
        user_id=user.id,
        month=month,
        category_id=payload.category_id,
        amount=payload.amount,
        currency=user.base_currency,
        warn_threshold_pct=payload.warn_threshold_pct,
    )
    db.add(budget)
    db.flush()
    audit.record(db, user_id=user.id, action="budget.create", entity_type="budget",
                 entity_id=budget.id)
    db.commit()
    return _status_of(db, user, budget)


@router.patch("/{budget_id}", response_model=BudgetStatusOut)
def update_budget(
    budget_id: uuid.UUID,
    payload: BudgetUpdate,
    user: User = Depends(authenticated_user),
    db: Session = Depends(get_db),
) -> BudgetStatusOut:
    budget = _owned(db, user, budget_id)
    if payload.amount is not None:
        budget.amount = payload.amount
    if payload.warn_threshold_pct is not None:
        budget.warn_threshold_pct = payload.warn_threshold_pct
    audit.record(db, user_id=user.id, action="budget.update", entity_type="budget",
                 entity_id=budget.id)
    db.commit()
    db.refresh(budget)
    return _status_of(db, user, budget)


@router.delete("/{budget_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_budget(
    budget_id: uuid.UUID, user: User = Depends(authenticated_user), db: Session = Depends(get_db)
) -> Response:
    budget = _owned(db, user, budget_id)
    db.delete(budget)
    audit.record(db, user_id=user.id, action="budget.delete", entity_type="budget",
                 entity_id=budget_id)
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post("/copy", response_model=BudgetReportOut)
def copy_budgets(
    payload: BudgetCopyIn, user: User = Depends(authenticated_user), db: Session = Depends(get_db)
) -> BudgetReportOut:
    """Copy budgets from one month to another, skipping ones that already exist there."""
    source, target = parse_month(payload.from_month), parse_month(payload.to_month)
    if source == target:
        raise bad_request("Choose two different months")
    existing = {
        b.category_id
        for b in db.scalars(select(Budget).where(Budget.user_id == user.id, Budget.month == target))
    }
    copied = 0
    for b in db.scalars(select(Budget).where(Budget.user_id == user.id, Budget.month == source)):
        if b.category_id in existing:
            continue
        if b.category is not None and not b.category.is_active:
            continue
        db.add(
            Budget(
                user_id=user.id,
                month=target,
                category_id=b.category_id,
                amount=b.amount,
                currency=b.currency,
                warn_threshold_pct=b.warn_threshold_pct,
            )
        )
        copied += 1
    audit.record(db, user_id=user.id, action="budget.copy", metadata={"copied": copied})
    db.commit()
    return BudgetReportOut.model_validate(reports.budget_report(db, user, target))
