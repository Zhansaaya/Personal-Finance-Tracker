"""Management commands.

    python -m app.cli seed-demo [--email demo@example.com]
    python -m app.cli create-user --email you@example.com
    python -m app.cli process-recurring
    python -m app.cli purge-imports

``seed-demo`` creates a local demo account with synthetic data only. The password is
taken from the DEMO_PASSWORD environment variable or generated randomly and printed
once. It refuses to run when ENVIRONMENT=production.
"""

from __future__ import annotations

import argparse
import getpass
import os
import random
import secrets
import sys
from datetime import date, timedelta
from decimal import Decimal

from sqlalchemy import select

from app.core.config import get_settings
from app.db.session import get_sessionmaker
from app.models import Budget, Category, RecurringRule, Transaction, User
from app.services import recurring, users
from app.services.periods import add_months, month_start, today_in_timezone


def _category_map(db, user: User) -> dict[str, Category]:
    return {c.name: c for c in db.scalars(select(Category).where(Category.user_id == user.id))}


def _seed_transactions(db, user: User, today: date) -> int:
    """Six months of deterministic synthetic activity."""
    rng = random.Random(20261025)  # fixed seed: same demo data every time
    cats = _category_map(db, user)
    first_month = add_months(month_start(today), -5)
    created = 0

    def add(day: date, tx_type: str, cat: str, amount: str, desc: str, payee: str | None = None):
        nonlocal created
        if day > today:
            return
        db.add(
            Transaction(
                user_id=user.id, type=tx_type, amount=Decimal(amount), currency=user.base_currency,
                category_id=cats[cat].id, transaction_date=day, description=desc, payee=payee,
            )
        )
        created += 1

    for offset in range(6):
        m = add_months(first_month, offset)
        add(m.replace(day=5), "income", "Salary", "450000.00", "Monthly salary",
            "Demo Employer LLP")
        if offset % 2 == 0:
            add(m.replace(day=18), "income", "Freelance income",
                f"{rng.randrange(60, 140) * 1000}.00", "Website project", "Example Client")
        add(m.replace(day=1), "expense", "Housing", "180000.00", "Rent", "Demo Property")
        add(m.replace(day=10), "expense", "Utilities",
            f"{rng.randrange(18, 32) * 1000}.{rng.randrange(0, 100):02d}", "Electricity & water")
        add(m.replace(day=12), "expense", "Subscriptions", "4990.00", "Music streaming")
        add(m.replace(day=20), "expense", "Education", "25000.00", "Online course")
        for week in range(4):
            day = m + timedelta(days=2 + week * 7)
            groceries = rng.randrange(14, 38) * 1000 + rng.randrange(0, 999)
            add(day, "expense", "Food and groceries", f"{groceries}.{rng.randrange(0, 100):02d}",
                "Weekly groceries", "Demo Market")
            add(day + timedelta(days=1), "expense", "Transport",
                f"{rng.randrange(2, 9) * 500}.00", "Taxi & bus")
        add(m.replace(day=15), "expense", "Entertainment",
            f"{rng.randrange(5, 20) * 1000}.00", "Cinema and dinner")
        add(m.replace(day=22), "expense", "Shopping",
            f"{rng.randrange(10, 60) * 1000}.00", "Clothes")
        add(m.replace(day=25), "expense", "Health and personal care",
            f"{rng.randrange(3, 15) * 1000}.00", "Pharmacy")
    return created


def seed_demo(email: str) -> int:
    settings = get_settings()
    if settings.is_production:
        print("Refusing to seed demo data in production.", file=sys.stderr)
        return 1
    db = get_sessionmaker()()
    try:
        user = users.find_user_by_email(db, email)
        password = None
        if user is None:
            password = os.environ.get("DEMO_PASSWORD") or secrets.token_urlsafe(12) + "1a"
            user = users.register_user(db, email, password, "Demo User")
            print(f"Created demo user {email}")
        else:
            users.ensure_default_categories(db, user)
            print(f"Demo user {email} already exists; keeping its data")
        db.flush()
        today = today_in_timezone(user.timezone)
        has_tx = db.scalar(select(Transaction.id).where(Transaction.user_id == user.id).limit(1))
        if has_tx is None:
            n = _seed_transactions(db, user, today)
            cats = _category_map(db, user)
            month = month_start(today)
            db.add(Budget(user_id=user.id, month=month, amount=Decimal("400000.00"),
                          currency=user.base_currency))
            for name, amount in (("Food and groceries", "120000.00"), ("Transport", "20000.00"),
                                 ("Entertainment", "15000.00"), ("Shopping", "40000.00")):
                db.add(Budget(user_id=user.id, month=month, category_id=cats[name].id,
                              amount=Decimal(amount), currency=user.base_currency))
            for desc, cat, amount, freq, start in (
                ("Rent", "Housing", "180000.00", "monthly", add_months(month, 1)),
                ("Music streaming", "Subscriptions", "4990.00", "monthly",
                 add_months(month, 1).replace(day=12)),
                ("Car insurance", "Other expenses", "96000.00", "yearly",
                 today + timedelta(days=20)),
            ):
                rule = RecurringRule(
                    user_id=user.id, type="expense", amount=Decimal(amount),
                    currency=user.base_currency, category_id=cats[cat].id, description=desc,
                    frequency=freq, interval_count=1, start_date=start, status="active",
                )
                recurring.reschedule_from_today(rule, today)
                db.add(rule)
            print(f"Seeded {n} synthetic transactions, budgets and recurring rules")
        db.commit()
        if password and not os.environ.get("DEMO_PASSWORD"):
            print(f"Generated password (shown once): {password}")
        return 0
    finally:
        db.close()


def create_user(email: str) -> int:
    password = getpass.getpass("Password: ")
    if len(password) < 10:
        print("Password must be at least 10 characters", file=sys.stderr)
        return 1
    db = get_sessionmaker()()
    try:
        users.register_user(db, email, password, None)
        db.commit()
        print(f"Created user {email}")
        return 0
    finally:
        db.close()


def process_recurring() -> int:
    db = get_sessionmaker()()
    try:
        result = recurring.process_due(db)
        db.commit()
        print(
            f"Generated {result['generated']} transactions "
            f"from {result['rules_processed']} rules"
        )
        return 0
    finally:
        db.close()


def purge_imports() -> int:
    from app.services.imports import purge_stale_previews

    db = get_sessionmaker()()
    try:
        n = purge_stale_previews(db)
        db.commit()
        print(f"Discarded {n} stale import previews")
        return 0
    finally:
        db.close()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m app.cli")
    sub = parser.add_subparsers(dest="command", required=True)
    seed = sub.add_parser("seed-demo", help="Create a demo user with synthetic data")
    seed.add_argument("--email", default="demo@example.com")
    cu = sub.add_parser("create-user", help="Create a user (prompts for a password)")
    cu.add_argument("--email", required=True)
    sub.add_parser("process-recurring", help="Generate due recurring transactions")
    sub.add_parser("purge-imports", help="Discard abandoned CSV previews")
    args = parser.parse_args(argv)
    if args.command == "seed-demo":
        return seed_demo(args.email)
    if args.command == "create-user":
        return create_user(args.email)
    if args.command == "process-recurring":
        return process_recurring()
    return purge_imports()


if __name__ == "__main__":
    raise SystemExit(main())
