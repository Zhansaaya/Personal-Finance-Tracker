from __future__ import annotations

import uuid
from datetime import date
from typing import Literal

from fastapi import APIRouter, Depends, Query
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import authenticated_user
from app.core.errors import bad_request
from app.db.session import get_db
from app.models import Transaction, User
from app.schemas import (
    MONTH_PATTERN,
    BudgetReportOut,
    CashflowOut,
    CategoryBreakdownOut,
    ComparisonOut,
    DashboardOut,
    SummaryOut,
    TransactionOut,
)
from app.services import recurring, reports
from app.services.budgets import parse_month
from app.services.periods import Period, current_month

router = APIRouter(tags=["reports"])


def resolve_period(user: User, start: date | None, end: date | None) -> Period:
    """Default to the current calendar month in the user's time zone."""
    if start is None and end is None:
        return current_month(user.timezone)
    if start is None or end is None:
        raise bad_request("Provide both start and end, or neither")
    if end < start:
        raise bad_request("End date must not be before start date")
    period = Period(start, end)
    if period.days > reports.MAX_REPORT_DAYS:
        raise bad_request(f"Reports are limited to {reports.MAX_REPORT_DAYS} days")
    return period


def period_params(
    start: date | None = None,
    end: date | None = None,
    user: User = Depends(authenticated_user),
) -> Period:
    return resolve_period(user, start, end)


@router.get("/dashboard", response_model=DashboardOut)
def dashboard(
    period: Period = Depends(period_params),
    category_id: list[uuid.UUID] | None = Query(default=None),
    user: User = Depends(authenticated_user),
    db: Session = Depends(get_db),
) -> DashboardOut:
    summary = reports.summary(db, user, period, category_id)
    top = reports.category_totals(db, user, period, "expense")["items"][:5]
    recent = db.scalars(
        select(Transaction)
        .where(Transaction.user_id == user.id)
        .order_by(Transaction.transaction_date.desc(), Transaction.created_at.desc())
        .limit(8)
    ).unique()
    has_any = db.scalar(select(Transaction.id).where(Transaction.user_id == user.id).limit(1))
    budget = None
    if period.start.year == period.end.year and period.start.month == period.end.month:
        budget = reports.budget_report(db, user, period.start)
    return DashboardOut.model_validate(
        {
            "summary": summary,
            "top_expense_categories": top,
            "recent_transactions": [TransactionOut.model_validate(t) for t in recent],
            "upcoming": recurring.upcoming(db, user, days=30)[:8],
            "budget": budget,
            "has_any_transactions": has_any is not None,
        }
    )


@router.get("/reports/summary", response_model=SummaryOut)
def summary(
    period: Period = Depends(period_params),
    category_id: list[uuid.UUID] | None = Query(default=None),
    user: User = Depends(authenticated_user),
    db: Session = Depends(get_db),
) -> SummaryOut:
    return SummaryOut.model_validate(reports.summary(db, user, period, category_id))


@router.get("/reports/categories", response_model=CategoryBreakdownOut)
def categories(
    period: Period = Depends(period_params),
    type: Literal["income", "expense"] = "expense",
    user: User = Depends(authenticated_user),
    db: Session = Depends(get_db),
) -> CategoryBreakdownOut:
    return CategoryBreakdownOut.model_validate(reports.category_totals(db, user, period, type))


@router.get("/reports/cashflow", response_model=CashflowOut)
def cashflow(
    period: Period = Depends(period_params),
    granularity: Literal["day", "week", "month"] = "month",
    user: User = Depends(authenticated_user),
    db: Session = Depends(get_db),
) -> CashflowOut:
    if granularity == "day" and period.days > 400:
        raise bad_request("Daily granularity is limited to 400 days; use week or month")
    return CashflowOut.model_validate(reports.cashflow(db, user, period, granularity))


@router.get("/reports/budget", response_model=BudgetReportOut)
def budget_vs_actual(
    month: str = Query(..., pattern=MONTH_PATTERN, examples=["2026-10"]),
    user: User = Depends(authenticated_user),
    db: Session = Depends(get_db),
) -> BudgetReportOut:
    return BudgetReportOut.model_validate(reports.budget_report(db, user, parse_month(month)))


@router.get("/reports/compare", response_model=ComparisonOut)
def compare(
    a_start: date,
    a_end: date,
    b_start: date,
    b_end: date,
    user: User = Depends(authenticated_user),
    db: Session = Depends(get_db),
) -> ComparisonOut:
    a = resolve_period(user, a_start, a_end)
    b = resolve_period(user, b_start, b_end)
    return ComparisonOut.model_validate(reports.compare(db, user, a, b))
