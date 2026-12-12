import threading
import uuid
from datetime import UTC, date, datetime, timedelta

from sqlalchemy import func, select

from app.models import RecurringOccurrence, RecurringRule, Transaction
from app.services import recurring
from app.services.periods import today_in_timezone


def _rule(api, **fields):
    body = {
        "type": "expense",
        "amount": "4990.00",
        "frequency": "monthly",
        "start_date": date.today().isoformat(),
        "category_id": api.category_id("Subscriptions"),
        "description": "Streaming",
    }
    body.update(fields)
    r = api.post("/api/v1/recurring", json=body)
    assert r.status_code == 201, r.text
    return r.json()


def _count(db, rule_id):
    return db.scalar(
        select(func.count()).select_from(Transaction).where(
            Transaction.recurring_rule_id == uuid.UUID(rule_id)
        )
    )


def test_creating_rule_never_backfills_history(alice, db):
    today = today_in_timezone("Asia/Almaty")
    start = today - timedelta(days=400)
    rule = _rule(alice, start_date=start.isoformat())
    nxt = date.fromisoformat(rule["next_occurrence"])
    assert nxt >= today
    alice.post("/api/v1/recurring/process")
    db.expire_all()
    generated = _count(db, rule["id"])
    assert generated == (1 if nxt == today else 0)


def test_processing_is_idempotent(alice, db):
    rule = _rule(alice, start_date=today_in_timezone("Asia/Almaty").isoformat())
    first = alice.post("/api/v1/recurring/process").json()
    second = alice.post("/api/v1/recurring/process").json()
    assert first["generated"] == 1
    assert second["generated"] == 0
    db.expire_all()
    assert _count(db, rule["id"]) == 1
    tx = alice.get("/api/v1/transactions", params={"recurring_rule_id": rule["id"]}).json()
    assert tx["items"][0]["amount"] == "4990.00"


def _backdate(db, rule_id, start: date):
    rule = db.get(RecurringRule, uuid.UUID(rule_id))
    rule.start_date = start
    rule.next_occurrence = start
    db.commit()
    return rule


def test_catch_up_handles_month_end_and_does_not_duplicate(alice, db):
    rule = _rule(alice, start_date="2099-01-31")
    _backdate(db, rule["id"], date(2026, 1, 31))
    now = datetime(2026, 5, 1, 12, 0, tzinfo=UTC)
    result = recurring.process_due(db, now=now)
    db.commit()
    assert result["generated"] == 4
    dates = sorted(
        db.scalars(select(Transaction.transaction_date).where(
            Transaction.recurring_rule_id == uuid.UUID(rule["id"]))).all()
    )
    assert dates == [date(2026, 1, 31), date(2026, 2, 28), date(2026, 3, 31), date(2026, 4, 30)]
    db.expire_all()
    assert db.get(RecurringRule, uuid.UUID(rule["id"])).next_occurrence == date(2026, 5, 31)
    # Running again for the same moment, or a later one, never duplicates old dates.
    assert recurring.process_due(db, now=now)["generated"] == 0
    db.commit()
    later = recurring.process_due(db, now=datetime(2026, 6, 1, 12, 0, tzinfo=UTC))
    db.commit()
    assert later["generated"] == 1
    assert _count(db, rule["id"]) == 5


def test_deleted_generated_transaction_is_not_regenerated(alice, db):
    rule = _rule(alice, start_date="2099-01-01", frequency="daily")
    _backdate(db, rule["id"], date(2026, 3, 1))
    now = datetime(2026, 3, 3, 12, 0, tzinfo=UTC)
    recurring.process_due(db, now=now)
    db.commit()
    assert _count(db, rule["id"]) == 3
    first = db.scalar(select(Transaction).where(
        Transaction.recurring_rule_id == uuid.UUID(rule["id"])).order_by(
        Transaction.transaction_date))
    alice.delete(f"/api/v1/transactions/{first.id}")
    # Force a re-run from the beginning: occurrences already claimed are skipped.
    _backdate(db, rule["id"], date(2026, 3, 1))
    assert recurring.process_due(db, now=now)["generated"] == 0
    db.commit()
    assert _count(db, rule["id"]) == 2
    occurrences = db.scalar(select(func.count()).select_from(RecurringOccurrence))
    assert occurrences == 3


def test_end_date_ends_rule(alice, db):
    rule = _rule(alice, start_date="2099-01-01", frequency="weekly")
    r = db.get(RecurringRule, uuid.UUID(rule["id"]))
    r.start_date = date(2026, 3, 2)
    r.next_occurrence = date(2026, 3, 2)
    r.end_date = date(2026, 3, 16)
    db.commit()
    recurring.process_due(db, now=datetime(2026, 4, 1, tzinfo=UTC))
    db.commit()
    db.expire_all()
    r = db.get(RecurringRule, uuid.UUID(rule["id"]))
    assert _count(db, rule["id"]) == 3
    assert r.status == "ended" and r.next_occurrence is None


def test_pause_resume_cancel_and_edit(alice, db):
    rule = _rule(alice, start_date="2099-06-15")
    rid = rule["id"]
    paused = alice.post(f"/api/v1/recurring/{rid}/pause").json()
    assert paused["status"] == "paused"
    assert alice.post(f"/api/v1/recurring/{rid}/pause").status_code == 409
    assert alice.get("/api/v1/recurring/upcoming", params={"days": 366}).json() == []
    resumed = alice.post(f"/api/v1/recurring/{rid}/resume").json()
    assert resumed["status"] == "active" and resumed["next_occurrence"] == "2099-06-15"
    edited = alice.patch(f"/api/v1/recurring/{rid}",
                         json={"amount": "5990.00", "start_date": "2099-07-31"}).json()
    assert edited["amount"] == "5990.00" and edited["next_occurrence"] == "2099-07-31"
    bad = alice.patch(f"/api/v1/recurring/{rid}", json={"end_date": "2099-01-01"})
    assert bad.status_code == 400
    cancelled = alice.post(f"/api/v1/recurring/{rid}/cancel").json()
    assert cancelled["status"] == "ended" and cancelled["next_occurrence"] is None
    assert alice.patch(f"/api/v1/recurring/{rid}", json={"amount": "1.00"}).status_code == 409


def test_edits_do_not_change_already_generated_transactions(alice, db):
    rule = _rule(alice, start_date=today_in_timezone("Asia/Almaty").isoformat())
    alice.post("/api/v1/recurring/process")
    alice.patch(f"/api/v1/recurring/{rule['id']}", json={"amount": "1.00"})
    items = alice.get("/api/v1/transactions",
                      params={"recurring_rule_id": rule["id"]}).json()["items"]
    assert [i["amount"] for i in items] == ["4990.00"]
    # Deleting the rule keeps the generated transaction.
    alice.delete(f"/api/v1/recurring/{rule['id']}")
    assert alice.get("/api/v1/transactions").json()["total"] == 1


def test_upcoming_lists_future_occurrences(alice):
    today = today_in_timezone("Asia/Almaty")
    _rule(alice, start_date=(today + timedelta(days=3)).isoformat(), frequency="weekly",
          description="Gym")
    upcoming = alice.get("/api/v1/recurring/upcoming", params={"days": 30}).json()
    assert len(upcoming) in (4, 5)
    assert upcoming[0]["date"] == (today + timedelta(days=3)).isoformat()
    assert upcoming[0]["description"] == "Gym"


def test_invalid_rules_rejected(alice):
    cat = alice.category_id("Subscriptions")
    base = {"type": "expense", "amount": "1.00", "category_id": cat, "frequency": "monthly"}
    r = alice.post("/api/v1/recurring", json={**base, "start_date": "2026-01-10",
                                               "end_date": "2026-01-01"})
    assert r.status_code == 422
    r = alice.post("/api/v1/recurring", json={**base, "start_date": "2020-01-10",
                                               "end_date": "2020-12-31"})
    assert r.status_code == 400  # entirely in the past: nothing to schedule
    r = alice.post("/api/v1/recurring", json={**base, "frequency": "hourly",
                                               "start_date": "2099-01-01"})
    assert r.status_code == 422


def test_concurrent_processing_creates_no_duplicates(alice, db, engine):
    from app.db.session import get_sessionmaker

    rule = _rule(alice, start_date="2099-01-01", frequency="daily")
    _backdate(db, rule["id"], date(2026, 1, 1))
    now = datetime(2026, 1, 20, 12, tzinfo=UTC)
    results: list[int] = []

    def worker():
        session = get_sessionmaker()()
        try:
            results.append(recurring.process_due(session, now=now)["generated"])
            session.commit()
        finally:
            session.close()

    threads = [threading.Thread(target=worker) for _ in range(4)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert sum(results) == 20
    assert _count(db, rule["id"]) == 20
