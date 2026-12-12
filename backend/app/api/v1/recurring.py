from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, Query, Response, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import authenticated_user
from app.core.errors import bad_request, conflict, not_found
from app.db.session import get_db
from app.models import RecurringRule, User
from app.schemas import (
    ProcessResultOut,
    RecurringIn,
    RecurringOut,
    RecurringUpdate,
    UpcomingOut,
)
from app.services import audit
from app.services import recurring as service
from app.services.categories import require_assignable
from app.services.periods import today_in_timezone

router = APIRouter(prefix="/recurring", tags=["recurring"])


def _owned(db: Session, user: User, rule_id: uuid.UUID) -> RecurringRule:
    rule = db.scalar(
        select(RecurringRule).where(RecurringRule.id == rule_id, RecurringRule.user_id == user.id)
    )
    if rule is None:
        raise not_found("Recurring rule")
    return rule


@router.get("", response_model=list[RecurringOut])
def list_rules(
    user: User = Depends(authenticated_user), db: Session = Depends(get_db)
) -> list[RecurringRule]:
    return list(
        db.scalars(
            select(RecurringRule)
            .where(RecurringRule.user_id == user.id)
            .order_by(RecurringRule.status, RecurringRule.next_occurrence.nulls_last())
        ).unique()
    )


@router.get("/upcoming", response_model=list[UpcomingOut])
def upcoming(
    days: int = Query(default=30, ge=1, le=366),
    user: User = Depends(authenticated_user),
    db: Session = Depends(get_db),
) -> list[dict]:
    return service.upcoming(db, user, days)


@router.post("/process", response_model=ProcessResultOut)
def process_now(
    user: User = Depends(authenticated_user), db: Session = Depends(get_db)
) -> dict[str, int]:
    """Generate the current user's due occurrences now (idempotent)."""
    result = service.process_due(db, user_id=user.id)
    audit.record(db, user_id=user.id, action="recurring.process", metadata=result)
    db.commit()
    return result


@router.post("", response_model=RecurringOut, status_code=status.HTTP_201_CREATED)
def create_rule(
    payload: RecurringIn, user: User = Depends(authenticated_user), db: Session = Depends(get_db)
) -> RecurringRule:
    require_assignable(db, user, payload.category_id, payload.type)
    rule = RecurringRule(
        user_id=user.id,
        type=payload.type,
        amount=payload.amount,
        currency=user.base_currency,
        category_id=payload.category_id,
        description=payload.description,
        payee=payload.payee,
        frequency=payload.frequency,
        interval_count=payload.interval_count,
        start_date=payload.start_date,
        end_date=payload.end_date,
        status="active",
    )
    service.reschedule_from_today(rule, today_in_timezone(user.timezone))
    if rule.next_occurrence is None:
        raise bad_request("This schedule has no occurrences from today onwards")
    db.add(rule)
    db.flush()
    audit.record(db, user_id=user.id, action="recurring.create", entity_type="recurring_rule",
                 entity_id=rule.id)
    db.commit()
    db.refresh(rule)
    return rule


@router.patch("/{rule_id}", response_model=RecurringOut)
def update_rule(
    rule_id: uuid.UUID,
    payload: RecurringUpdate,
    user: User = Depends(authenticated_user),
    db: Session = Depends(get_db),
) -> RecurringRule:
    """Edits apply to future occurrences only; generated transactions are unchanged."""
    rule = _owned(db, user, rule_id)
    if rule.status == "ended":
        raise conflict("This rule has ended; create a new one instead")
    changes = payload.model_dump(exclude_unset=True)
    if "category_id" in changes and changes["category_id"] is not None:
        require_assignable(
            db, user, changes["category_id"], rule.type, current_category_id=rule.category_id
        )
        rule.category_id = changes["category_id"]
    for field in ("amount", "frequency", "interval_count", "start_date"):
        if changes.get(field) is not None:
            setattr(rule, field, changes[field])
    for field in ("description", "payee"):
        if field in changes:
            setattr(rule, field, changes[field])
    if changes.get("clear_end_date"):
        rule.end_date = None
    elif changes.get("end_date") is not None:
        rule.end_date = changes["end_date"]
    if rule.end_date is not None and rule.end_date < rule.start_date:
        raise bad_request("End date must not be before start date")
    schedule_fields = {"frequency", "interval_count", "start_date", "end_date", "clear_end_date"}
    if schedule_fields & changes.keys():
        service.reschedule_from_today(rule, today_in_timezone(user.timezone))
    audit.record(db, user_id=user.id, action="recurring.update", entity_type="recurring_rule",
                 entity_id=rule.id, metadata={"fields": sorted(changes)})
    db.commit()
    db.refresh(rule)
    return rule


@router.post("/{rule_id}/pause", response_model=RecurringOut)
def pause_rule(
    rule_id: uuid.UUID, user: User = Depends(authenticated_user), db: Session = Depends(get_db)
) -> RecurringRule:
    rule = _owned(db, user, rule_id)
    if rule.status != "active":
        raise conflict(f"Only active rules can be paused (this one is {rule.status})")
    rule.status = "paused"
    audit.record(db, user_id=user.id, action="recurring.pause", entity_type="recurring_rule",
                 entity_id=rule.id)
    db.commit()
    db.refresh(rule)
    return rule


@router.post("/{rule_id}/resume", response_model=RecurringOut)
def resume_rule(
    rule_id: uuid.UUID, user: User = Depends(authenticated_user), db: Session = Depends(get_db)
) -> RecurringRule:
    rule = _owned(db, user, rule_id)
    if rule.status != "paused":
        raise conflict(f"Only paused rules can be resumed (this one is {rule.status})")
    rule.status = "active"
    # Occurrences missed while paused are skipped, not back-filled.
    service.reschedule_from_today(rule, today_in_timezone(user.timezone))
    audit.record(db, user_id=user.id, action="recurring.resume", entity_type="recurring_rule",
                 entity_id=rule.id)
    db.commit()
    db.refresh(rule)
    return rule


@router.post("/{rule_id}/cancel", response_model=RecurringOut)
def cancel_rule(
    rule_id: uuid.UUID, user: User = Depends(authenticated_user), db: Session = Depends(get_db)
) -> RecurringRule:
    """Stop all future occurrences. Already generated transactions are kept."""
    rule = _owned(db, user, rule_id)
    rule.status = "ended"
    rule.next_occurrence = None
    audit.record(db, user_id=user.id, action="recurring.cancel", entity_type="recurring_rule",
                 entity_id=rule.id)
    db.commit()
    db.refresh(rule)
    return rule


@router.delete("/{rule_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_rule(
    rule_id: uuid.UUID, user: User = Depends(authenticated_user), db: Session = Depends(get_db)
) -> Response:
    """Delete the rule. Generated transactions stay and lose their link to the rule."""
    rule = _owned(db, user, rule_id)
    db.delete(rule)
    audit.record(db, user_id=user.id, action="recurring.delete", entity_type="recurring_rule",
                 entity_id=rule_id)
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)
