"""Recurring rules: scheduling, idempotent generation and upcoming occurrences.

Policy (documented in README):
* A rule never back-fills history. On creation (and on resume or schedule edits) the
  next occurrence is the first scheduled date on or after *today* in the user's time
  zone, even if ``start_date`` is earlier.
* Processing generates every due occurrence up to today. Each occurrence is first
  claimed in ``recurring_occurrences`` (unique on rule + date) and only then turned
  into a transaction, so re-running the processor — concurrently or not — can never
  create duplicates. Deleting a generated transaction does not cause it to be
  regenerated.
* Editing a rule affects future occurrences only; transactions that were already
  generated are left untouched.
* Pausing stops generation; occurrences that fall inside the paused interval are
  skipped, not back-filled, when the rule is resumed.
"""

from __future__ import annotations

import logging
import uuid
from datetime import UTC, date, datetime, timedelta
from typing import Any

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.models import RecurringOccurrence, RecurringRule, Transaction, User
from app.schemas import CategoryBrief
from app.services.periods import today_in_timezone
from app.services.recurrence import Schedule

logger = logging.getLogger("app.recurring")
MAX_CATCH_UP = 400  # safety valve per rule per run


def schedule_of(rule: RecurringRule) -> Schedule:
    return Schedule(
        start_date=rule.start_date,
        frequency=rule.frequency,
        interval=rule.interval_count,
        end_date=rule.end_date,
    )


def reschedule_from_today(rule: RecurringRule, today: date) -> None:
    """Point ``next_occurrence`` at the first date on/after max(start, today)."""
    nxt = schedule_of(rule).first_on_or_after(max(rule.start_date, today))
    rule.next_occurrence = nxt
    if nxt is None and rule.status != "paused":
        rule.status = "ended"


def _claim_and_generate(db: Session, rule: RecurringRule, when: date) -> bool:
    claimed = db.execute(
        insert(RecurringOccurrence)
        .values(id=uuid.uuid4(), rule_id=rule.id, user_id=rule.user_id, scheduled_date=when)
        .on_conflict_do_nothing(constraint="uq_occurrence_rule_date")
        .returning(RecurringOccurrence.id)
    ).scalar_one_or_none()
    if claimed is None:
        return False  # already generated earlier
    tx = Transaction(
        user_id=rule.user_id,
        type=rule.type,
        amount=rule.amount,
        currency=rule.currency,
        category_id=rule.category_id,
        transaction_date=when,
        description=rule.description,
        payee=rule.payee,
        recurring_rule_id=rule.id,
    )
    db.add(tx)
    db.flush()
    db.get(RecurringOccurrence, claimed).transaction_id = tx.id
    return True


def process_rule(db: Session, rule: RecurringRule, today: date) -> int:
    if rule.status != "active" or rule.next_occurrence is None:
        return 0
    if rule.next_occurrence > today:
        return 0
    generated = 0
    for when in schedule_of(rule).between(rule.next_occurrence, today, limit=MAX_CATCH_UP):
        if _claim_and_generate(db, rule, when):
            generated += 1
    nxt = schedule_of(rule).first_on_or_after(today + timedelta(days=1))
    rule.next_occurrence = nxt
    if nxt is None:
        rule.status = "ended"
    return generated


def process_due(
    db: Session, *, user_id: uuid.UUID | None = None, now: datetime | None = None
) -> dict[str, int]:
    """Generate all due occurrences. Rows are locked with SKIP LOCKED so several
    workers (or a worker plus a manual trigger) never process the same rule at once."""
    current = now or datetime.now(UTC)
    # Prefilter: no time zone is more than 14 hours ahead of UTC.
    horizon = (current + timedelta(hours=14)).date()
    query = (
        select(RecurringRule, User.timezone)
        .join(User, User.id == RecurringRule.user_id)
        .where(
            RecurringRule.status == "active",
            RecurringRule.next_occurrence.is_not(None),
            RecurringRule.next_occurrence <= horizon,
        )
        .with_for_update(of=RecurringRule, skip_locked=True)
    )
    if user_id is not None:
        query = query.where(RecurringRule.user_id == user_id)
    generated = processed = 0
    for rule, tz_name in db.execute(query).all():
        today = today_in_timezone(tz_name, current)
        with db.begin_nested():
            count = process_rule(db, rule, today)
        if count:
            processed += 1
            generated += count
    logger.info("Recurring processing: %s rules, %s transactions", processed, generated)
    return {"generated": generated, "rules_processed": processed}


def upcoming(
    db: Session, user: User, days: int = 30, now: datetime | None = None
) -> list[dict[str, Any]]:
    today = today_in_timezone(user.timezone, now)
    end = today + timedelta(days=days)
    rules = db.scalars(
        select(RecurringRule).where(
            RecurringRule.user_id == user.id,
            RecurringRule.status == "active",
            RecurringRule.next_occurrence.is_not(None),
        )
    ).all()
    items: list[dict[str, Any]] = []
    for rule in rules:
        start = max(rule.next_occurrence or today, today)
        for when in schedule_of(rule).between(start, end, limit=60):
            items.append(
                {
                    "rule_id": rule.id,
                    "date": when,
                    "type": rule.type,
                    "amount": rule.amount,
                    "currency": rule.currency,
                    "description": rule.description,
                    "category": CategoryBrief.model_validate(rule.category),
                }
            )
    items.sort(key=lambda i: (i["date"], i["description"] or ""))
    return items
