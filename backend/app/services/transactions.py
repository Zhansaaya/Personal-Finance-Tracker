from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from typing import Any

from sqlalchemy import Select, func, or_, select
from sqlalchemy.orm import Session

from app.core.errors import bad_request, not_found
from app.models import Transaction, User
from app.schemas import TransactionIn, TransactionUpdate
from app.services.categories import require_assignable
from app.services.csv_parsing import fingerprint

SORT_FIELDS = {
    "date": Transaction.transaction_date,
    "amount": Transaction.amount,
    "created": Transaction.created_at,
}


@dataclass
class TransactionFilters:
    start: date | None = None
    end: date | None = None
    type: str | None = None
    category_ids: list[uuid.UUID] | None = None
    min_amount: Decimal | None = None
    max_amount: Decimal | None = None
    search: str | None = None
    import_job_id: uuid.UUID | None = None
    recurring_rule_id: uuid.UUID | None = None


def _escape_like(text: str) -> str:
    return text.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def apply_filters(query: Select[Any], user: User, f: TransactionFilters) -> Select[Any]:
    query = query.where(Transaction.user_id == user.id)
    if f.start:
        query = query.where(Transaction.transaction_date >= f.start)
    if f.end:
        query = query.where(Transaction.transaction_date <= f.end)
    if f.type:
        query = query.where(Transaction.type == f.type)
    if f.category_ids:
        query = query.where(Transaction.category_id.in_(f.category_ids))
    if f.min_amount is not None:
        query = query.where(Transaction.amount >= f.min_amount)
    if f.max_amount is not None:
        query = query.where(Transaction.amount <= f.max_amount)
    if f.import_job_id:
        query = query.where(Transaction.import_job_id == f.import_job_id)
    if f.recurring_rule_id:
        query = query.where(Transaction.recurring_rule_id == f.recurring_rule_id)
    if f.search:
        pattern = f"%{_escape_like(f.search.strip())}%"
        query = query.where(
            or_(
                Transaction.description.ilike(pattern, escape="\\"),
                Transaction.payee.ilike(pattern, escape="\\"),
                Transaction.notes.ilike(pattern, escape="\\"),
            )
        )
    return query


def validate_filters(f: TransactionFilters) -> None:
    if f.start and f.end and f.end < f.start:
        raise bad_request("End date must not be before start date")
    if f.min_amount is not None and f.max_amount is not None and f.max_amount < f.min_amount:
        raise bad_request("Maximum amount must not be below minimum amount")


def list_transactions(
    db: Session,
    user: User,
    f: TransactionFilters,
    *,
    sort: str = "date",
    order: str = "desc",
    page: int = 1,
    page_size: int = 25,
) -> tuple[list[Transaction], int]:
    validate_filters(f)
    total = db.scalar(apply_filters(select(func.count(Transaction.id)), user, f)) or 0
    column = SORT_FIELDS.get(sort, Transaction.transaction_date)
    ordering = column.desc() if order == "desc" else column.asc()
    query = (
        apply_filters(select(Transaction), user, f)
        .order_by(ordering, Transaction.created_at.desc(), Transaction.id)
        .offset((page - 1) * page_size)
        .limit(page_size)
    )
    return list(db.scalars(query).unique()), total


def get_owned(db: Session, user: User, transaction_id: uuid.UUID) -> Transaction:
    tx = db.scalar(
        select(Transaction).where(Transaction.id == transaction_id, Transaction.user_id == user.id)
    )
    if tx is None:
        raise not_found("Transaction")
    return tx


def create(db: Session, user: User, data: TransactionIn) -> Transaction:
    currency = data.currency or user.base_currency
    if currency != user.base_currency:
        raise bad_request(
            f"Only your base currency ({user.base_currency}) is supported in this version",
            code="currency_not_supported",
        )
    require_assignable(db, user, data.category_id, data.type)
    tx = Transaction(
        user_id=user.id,
        type=data.type,
        amount=data.amount,
        currency=currency,
        category_id=data.category_id,
        transaction_date=data.transaction_date,
        description=data.description,
        payee=data.payee,
        notes=data.notes,
    )
    db.add(tx)
    db.flush()
    return tx


def update(db: Session, user: User, tx: Transaction, data: TransactionUpdate) -> Transaction:
    changes = data.model_dump(exclude_unset=True)
    new_type = changes.get("type", tx.type)
    new_category = changes.get("category_id", tx.category_id)
    if "type" in changes or "category_id" in changes:
        require_assignable(db, user, new_category, new_type, current_category_id=tx.category_id)
    for field in ("type", "amount", "category_id", "transaction_date"):
        if field in changes:
            if changes[field] is None:
                raise bad_request(f"{field} cannot be empty")
            setattr(tx, field, changes[field])
    for field in ("description", "payee", "notes"):
        if field in changes:
            setattr(tx, field, changes[field])
    db.flush()
    db.refresh(tx)
    return tx


def existing_fingerprints(db: Session, user: User, start: date, end: date) -> set[str]:
    rows = db.execute(
        select(
            Transaction.transaction_date,
            Transaction.type,
            Transaction.amount,
            Transaction.description,
            Transaction.payee,
        ).where(
            Transaction.user_id == user.id,
            Transaction.transaction_date >= start,
            Transaction.transaction_date <= end,
        )
    )
    return {fingerprint(d, t, a, desc or payee) for d, t, a, desc, payee in rows}
