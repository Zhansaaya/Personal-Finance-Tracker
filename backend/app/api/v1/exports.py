"""CSV exports. Every export is built from the database for the signed-in user only.

Format: UTF-8 with BOM, comma separator, CRLF line endings, dates as YYYY-MM-DD,
amounts as plain decimals with a dot and two fraction digits (e.g. 1250.00).
Free-text fields are protected against spreadsheet formula injection.
"""

from __future__ import annotations

from fastapi import APIRouter, Depends, Query, Request, Response
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.deps import authenticated_user, client_ip
from app.api.v1.reports import period_params
from app.api.v1.transactions import filters_from_query
from app.core.errors import bad_request
from app.db.session import get_db
from app.models import Transaction, User
from app.schemas import MONTH_PATTERN
from app.services import audit, reports
from app.services import transactions as tx_service
from app.services.budgets import parse_month
from app.services.csv_export import build_csv
from app.services.periods import Period

router = APIRouter(prefix="/exports", tags=["exports"])
MAX_EXPORT_ROWS = 50_000


def _csv(content: bytes, filename: str) -> Response:
    return Response(
        content,
        media_type="text/csv; charset=utf-8",
        headers={
            "Content-Disposition": f'attachment; filename="{filename}"',
            "Cache-Control": "no-store",
        },
    )


def _log(db: Session, user: User, request: Request, kind: str, rows: int) -> None:
    audit.record(db, user_id=user.id, action="export.csv", ip_address=client_ip(request),
                 metadata={"kind": kind, "rows": rows})
    db.commit()


@router.get("/transactions.csv")
def export_transactions(
    request: Request,
    filters: tx_service.TransactionFilters = Depends(filters_from_query),
    user: User = Depends(authenticated_user),
    db: Session = Depends(get_db),
) -> Response:
    tx_service.validate_filters(filters)
    query = tx_service.apply_filters(select(Transaction), user, filters).order_by(
        Transaction.transaction_date, Transaction.created_at
    )
    limited = (
        tx_service.apply_filters(select(Transaction.id), user, filters)
        .limit(MAX_EXPORT_ROWS + 1)
        .subquery()
    )
    count = db.scalar(select(func.count()).select_from(limited))
    if count and count > MAX_EXPORT_ROWS:
        raise bad_request(f"Exports are limited to {MAX_EXPORT_ROWS} rows; narrow the filters")
    rows = [
        (
            t.transaction_date,
            t.type,
            t.amount,
            t.currency,
            t.category.name,
            t.payee,
            t.description,
            t.notes,
            t.id,
        )
        for t in db.scalars(query).unique()
    ]
    header = ["date", "type", "amount", "currency", "category", "payee", "description", "notes",
              "id"]
    start = filters.start.isoformat() if filters.start else "all"
    end = filters.end.isoformat() if filters.end else "all"
    _log(db, user, request, "transactions", len(rows))
    return _csv(build_csv(header, rows), f"transactions_{start}_{end}.csv")


@router.get("/monthly-summary.csv")
def export_monthly_summary(
    request: Request,
    period: Period = Depends(period_params),
    user: User = Depends(authenticated_user),
    db: Session = Depends(get_db),
) -> Response:
    data = reports.monthly_rows(db, user, period)
    rows = [
        (r["month"].strftime("%Y-%m"), r["income"], r["expense"], r["net"], user.base_currency)
        for r in data
    ]
    _log(db, user, request, "monthly_summary", len(rows))
    return _csv(
        build_csv(["month", "income", "expense", "net_cash_flow", "currency"], rows),
        f"monthly_summary_{period.start.isoformat()}_{period.end.isoformat()}.csv",
    )


@router.get("/category-totals.csv")
def export_category_totals(
    request: Request,
    period: Period = Depends(period_params),
    type: str = Query(default="expense", pattern="^(income|expense)$"),
    user: User = Depends(authenticated_user),
    db: Session = Depends(get_db),
) -> Response:
    data = reports.category_totals(db, user, period, type)
    rows = [
        (
            i["category"].name,
            type,
            i["total"],
            i["share_percent"] if i["share_percent"] is not None else "",
            i["transaction_count"],
            user.base_currency,
        )
        for i in data["items"]
    ]
    _log(db, user, request, "category_totals", len(rows))
    return _csv(
        build_csv(["category", "type", "total", "share_percent", "transactions", "currency"], rows),
        f"category_totals_{type}_{period.start.isoformat()}_{period.end.isoformat()}.csv",
    )


@router.get("/budget-report.csv")
def export_budget_report(
    request: Request,
    month: str = Query(..., pattern=MONTH_PATTERN),
    user: User = Depends(authenticated_user),
    db: Session = Depends(get_db),
) -> Response:
    data = reports.budget_report(db, user, parse_month(month))
    items = ([data["overall"]] if data["overall"] else []) + data["categories"]
    rows = [
        (
            data["month"],
            b["category"].name if b["category"] else "Overall",
            b["amount"],
            b["spent"],
            b["remaining"],
            b["percent_used"] if b["percent_used"] is not None else "",
            b["status"],
            b["currency"],
        )
        for b in items
    ]
    _log(db, user, request, "budget_report", len(rows))
    return _csv(
        build_csv(
            ["month", "budget", "amount", "spent", "remaining", "percent_used", "status",
             "currency"],
            rows,
        ),
        f"budget_report_{data['month']}.csv",
    )
