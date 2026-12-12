"""Reporting layer. All figures are aggregated in PostgreSQL from persisted
transactions, always filtered by ``user_id`` and by the user's base currency.

Definitions (also in README):
* income  = sum of ``income`` transactions in the period
* expense = sum of ``expense`` transactions in the period
* net cash flow = income - expense (this is not an account balance)
"""

from __future__ import annotations

import uuid
from datetime import date
from decimal import ROUND_HALF_UP, Decimal
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models import Budget, Category, Transaction, User
from app.schemas import CategoryBrief
from app.services import budgets as budget_rules
from app.services.money import CENT, ZERO, change, percent
from app.services.periods import Period, bucket_key, iter_buckets, month_period

MAX_REPORT_DAYS = 366 * 5


def period_json(period: Period) -> dict[str, Any]:
    return {"start": period.start, "end": period.end, "days": period.days}


def _base_filter(user: User, period: Period) -> list[Any]:
    return [
        Transaction.user_id == user.id,
        Transaction.currency == user.base_currency,
        Transaction.transaction_date >= period.start,
        Transaction.transaction_date <= period.end,
    ]


def totals(
    db: Session, user: User, period: Period, category_ids: list[uuid.UUID] | None = None
) -> dict[str, Any]:
    query = (
        select(Transaction.type, func.coalesce(func.sum(Transaction.amount), 0), func.count())
        .where(*_base_filter(user, period))
        .group_by(Transaction.type)
    )
    if category_ids:
        query = query.where(Transaction.category_id.in_(category_ids))
    income = expense = ZERO
    count = 0
    for tx_type, total, n in db.execute(query):
        if tx_type == "income":
            income = Decimal(total).quantize(CENT)
        else:
            expense = Decimal(total).quantize(CENT)
        count += n
    return {
        "income": income,
        "expense": expense,
        "net": (income - expense).quantize(CENT),
        "transaction_count": count,
    }


def summary(
    db: Session, user: User, period: Period, category_ids: list[uuid.UUID] | None = None
) -> dict[str, Any]:
    previous_period = period.previous()
    current = totals(db, user, period, category_ids)
    previous = totals(db, user, previous_period, category_ids)
    return {
        "currency": user.base_currency,
        "period": period_json(period),
        "previous_period": period_json(previous_period),
        "current": current,
        "previous": previous,
        "income_change": change(current["income"], previous["income"]),
        "expense_change": change(current["expense"], previous["expense"]),
        "net_change": change(current["net"], previous["net"]),
        "previous_has_data": previous["transaction_count"] > 0,
    }


def category_totals(
    db: Session, user: User, period: Period, tx_type: str = "expense"
) -> dict[str, Any]:
    rows = db.execute(
        select(Category, func.sum(Transaction.amount), func.count(Transaction.id))
        .select_from(Transaction)
        .join(Category, Category.id == Transaction.category_id)
        .where(*_base_filter(user, period), Transaction.type == tx_type)
        .group_by(Category.id)
        .order_by(func.sum(Transaction.amount).desc(), Category.name)
    ).all()
    grand_total = sum((Decimal(r[1]) for r in rows), ZERO).quantize(CENT)
    items = [
        {
            "category": CategoryBrief.model_validate(cat),
            "total": Decimal(total).quantize(CENT),
            "share_percent": percent(Decimal(total), grand_total),
            "transaction_count": n,
        }
        for cat, total, n in rows
    ]
    return {
        "currency": user.base_currency,
        "period": period_json(period),
        "type": tx_type,
        "total": grand_total,
        "items": items,
    }


def cashflow(db: Session, user: User, period: Period, granularity: str) -> dict[str, Any]:
    buckets = iter_buckets(period, granularity)
    data: dict[date, dict[str, Decimal]] = {
        b.start: {"income": ZERO, "expense": ZERO} for b in buckets
    }
    rows = db.execute(
        select(Transaction.transaction_date, Transaction.type, func.sum(Transaction.amount))
        .where(*_base_filter(user, period))
        .group_by(Transaction.transaction_date, Transaction.type)
    )
    for tx_date, tx_type, total in rows:
        key = max(bucket_key(tx_date, granularity), period.start)
        data[key][tx_type] += Decimal(total)
    points = []
    for b in buckets:
        income = data[b.start]["income"].quantize(CENT)
        expense = data[b.start]["expense"].quantize(CENT)
        points.append(
            {
                "start": b.start,
                "end": b.end,
                "income": income,
                "expense": expense,
                "net": (income - expense).quantize(CENT),
            }
        )
    return {
        "currency": user.base_currency,
        "period": period_json(period),
        "granularity": granularity,
        "points": points,
    }


def _spent_by_category(db: Session, user: User, period: Period) -> dict[uuid.UUID, Decimal]:
    rows = db.execute(
        select(Transaction.category_id, func.sum(Transaction.amount))
        .where(*_base_filter(user, period), Transaction.type == "expense")
        .group_by(Transaction.category_id)
    )
    return {cid: Decimal(total).quantize(CENT) for cid, total in rows}


def _budget_json(budget: Budget, spent: Decimal) -> dict[str, Any]:
    state = budget_rules.evaluate(budget.amount, spent, budget.warn_threshold_pct)
    return {
        "id": budget.id,
        "month": budget_rules.format_month(budget.month),
        "category": CategoryBrief.model_validate(budget.category) if budget.category else None,
        "amount": budget.amount,
        "currency": budget.currency,
        "warn_threshold_pct": budget.warn_threshold_pct,
        "spent": spent,
        "remaining": state.remaining,
        "percent_used": state.percent_used,
        "status": state.status,
    }


def budget_report(db: Session, user: User, month: date) -> dict[str, Any]:
    period = month_period(month.year, month.month)
    spent = _spent_by_category(db, user, period)
    total_spent = sum(spent.values(), ZERO).quantize(CENT)
    budget_rows = db.scalars(
        select(Budget)
        .where(
            Budget.user_id == user.id,
            Budget.month == period.start,
            Budget.currency == user.base_currency,
        )
        .order_by(Budget.created_at)
    ).all()
    overall = None
    categories = []
    budgeted_ids: set[uuid.UUID] = set()
    for budget in budget_rows:
        if budget.category_id is None:
            overall = _budget_json(budget, total_spent)
        else:
            budgeted_ids.add(budget.category_id)
            categories.append(_budget_json(budget, spent.get(budget.category_id, ZERO)))
    categories.sort(key=lambda b: (b["category"].name.lower() if b["category"] else ""))
    unbudgeted = sum(
        (v for cid, v in spent.items() if cid not in budgeted_ids), ZERO
    ).quantize(CENT)
    return {
        "month": budget_rules.format_month(period.start),
        "currency": user.base_currency,
        "overall": overall,
        "categories": categories,
        "unbudgeted_spending": unbudgeted,
        "total_spent": total_spent,
    }


def _daily(total: Decimal, days: int) -> Decimal:
    return (total / days).quantize(CENT, rounding=ROUND_HALF_UP)


def compare(db: Session, user: User, a: Period, b: Period) -> dict[str, Any]:
    """Compare period A (baseline) with period B. Changes are B relative to A."""
    totals_a = totals(db, user, a)
    totals_b = totals(db, user, b)
    by_cat_a = {item["category"].id: item for item in category_totals(db, user, a)["items"]}
    by_cat_b = {item["category"].id: item for item in category_totals(db, user, b)["items"]}
    categories = []
    for cid in by_cat_a.keys() | by_cat_b.keys():
        item = by_cat_b.get(cid) or by_cat_a[cid]
        value_a = by_cat_a[cid]["total"] if cid in by_cat_a else ZERO
        value_b = by_cat_b[cid]["total"] if cid in by_cat_b else ZERO
        only_in = None
        if cid not in by_cat_a:
            only_in = "b"
        elif cid not in by_cat_b:
            only_in = "a"
        categories.append(
            {
                "category": item["category"],
                "a": value_a,
                "b": value_b,
                "change": change(value_b, value_a),
                "only_in": only_in,
            }
        )
    categories.sort(key=lambda c: (-max(c["a"], c["b"]), c["category"].name.lower()))

    notes: list[str] = []
    different_lengths = a.days != b.days
    if different_lengths:
        notes.append(
            f"The periods have different lengths ({a.days} vs {b.days} days); "
            "compare average daily spending rather than totals."
        )
    if totals_a["transaction_count"] == 0:
        notes.append("Period A has no transactions, so percentage changes are undefined.")
    if totals_b["transaction_count"] == 0:
        notes.append("Period B has no transactions.")

    budget_a = budget_report(db, user, a.start) if a.is_full_month else None
    budget_b = budget_report(db, user, b.start) if b.is_full_month else None

    return {
        "currency": user.base_currency,
        "period_a": period_json(a),
        "period_b": period_json(b),
        "a": totals_a,
        "b": totals_b,
        "income_change": change(totals_b["income"], totals_a["income"]),
        "expense_change": change(totals_b["expense"], totals_a["expense"]),
        "net_change": change(totals_b["net"], totals_a["net"]),
        "average_daily_expense_a": _daily(totals_a["expense"], a.days),
        "average_daily_expense_b": _daily(totals_b["expense"], b.days),
        "different_lengths": different_lengths,
        "categories": categories,
        "budget_a": budget_a,
        "budget_b": budget_b,
        "notes": notes,
    }


def monthly_rows(db: Session, user: User, period: Period) -> list[dict[str, Any]]:
    """Per-month income/expense/net within the period (used by the summary export)."""
    return [
        {"month": p["start"], **{k: p[k] for k in ("income", "expense", "net")}}
        for p in cashflow(db, user, period, "month")["points"]
    ]

