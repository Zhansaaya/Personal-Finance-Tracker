from __future__ import annotations

import uuid
from datetime import date
from decimal import Decimal
from typing import Literal

from fastapi import APIRouter, Depends, Query, Response, status
from sqlalchemy.orm import Session

from app.api.deps import authenticated_user
from app.db.session import get_db
from app.models import Transaction, User
from app.schemas import TransactionIn, TransactionOut, TransactionPage, TransactionUpdate
from app.services import audit
from app.services import transactions as service

router = APIRouter(prefix="/transactions", tags=["transactions"])


def filters_from_query(
    start: date | None = None,
    end: date | None = None,
    type: Literal["income", "expense"] | None = None,
    category_id: list[uuid.UUID] | None = Query(default=None),
    min_amount: Decimal | None = Query(default=None, ge=0, max_digits=14, decimal_places=2),
    max_amount: Decimal | None = Query(default=None, ge=0, max_digits=14, decimal_places=2),
    search: str | None = Query(default=None, max_length=100),
    import_job_id: uuid.UUID | None = None,
    recurring_rule_id: uuid.UUID | None = None,
) -> service.TransactionFilters:
    return service.TransactionFilters(
        start=start,
        end=end,
        type=type,
        category_ids=category_id,
        min_amount=min_amount,
        max_amount=max_amount,
        search=search or None,
        import_job_id=import_job_id,
        recurring_rule_id=recurring_rule_id,
    )


@router.get("", response_model=TransactionPage)
def list_transactions(
    filters: service.TransactionFilters = Depends(filters_from_query),
    sort: Literal["date", "amount", "created"] = "date",
    order: Literal["asc", "desc"] = "desc",
    page: int = Query(default=1, ge=1, le=10_000),
    page_size: int = Query(default=25, ge=1, le=200),
    user: User = Depends(authenticated_user),
    db: Session = Depends(get_db),
) -> TransactionPage:
    items, total = service.list_transactions(
        db, user, filters, sort=sort, order=order, page=page, page_size=page_size
    )
    return TransactionPage(
        items=[TransactionOut.model_validate(t) for t in items],
        total=total,
        page=page,
        page_size=page_size,
    )


@router.post("", response_model=TransactionOut, status_code=status.HTTP_201_CREATED)
def create_transaction(
    payload: TransactionIn, user: User = Depends(authenticated_user), db: Session = Depends(get_db)
) -> Transaction:
    tx = service.create(db, user, payload)
    audit.record(db, user_id=user.id, action="transaction.create", entity_type="transaction",
                 entity_id=tx.id)
    db.commit()
    db.refresh(tx)
    return tx


@router.get("/{transaction_id}", response_model=TransactionOut)
def get_transaction(
    transaction_id: uuid.UUID,
    user: User = Depends(authenticated_user),
    db: Session = Depends(get_db),
) -> Transaction:
    return service.get_owned(db, user, transaction_id)


@router.patch("/{transaction_id}", response_model=TransactionOut)
def update_transaction(
    transaction_id: uuid.UUID,
    payload: TransactionUpdate,
    user: User = Depends(authenticated_user),
    db: Session = Depends(get_db),
) -> Transaction:
    tx = service.get_owned(db, user, transaction_id)
    service.update(db, user, tx, payload)
    audit.record(db, user_id=user.id, action="transaction.update", entity_type="transaction",
                 entity_id=tx.id, metadata={"fields": sorted(payload.model_fields_set)})
    db.commit()
    db.refresh(tx)
    return tx


@router.delete("/{transaction_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_transaction(
    transaction_id: uuid.UUID,
    user: User = Depends(authenticated_user),
    db: Session = Depends(get_db),
) -> Response:
    tx = service.get_owned(db, user, transaction_id)
    db.delete(tx)
    audit.record(db, user_id=user.id, action="transaction.delete", entity_type="transaction",
                 entity_id=transaction_id)
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)
