from datetime import date
from decimal import Decimal

from app.services.budgets import evaluate, format_month, parse_month


def test_budget_statuses():
    within = evaluate(Decimal("100.00"), Decimal("79.99"), 80)
    assert within.status == "within"
    assert within.remaining == Decimal("20.01")
    assert within.percent_used == Decimal("80.0")  # 79.99 rounds to 80.0 for display
    assert evaluate(Decimal("100.00"), Decimal("80.00"), 80).status == "nearing"
    exact = evaluate(Decimal("100.00"), Decimal("100.00"), 80)
    assert exact.status == "nearing"
    assert exact.remaining == Decimal("0.00")
    over = evaluate(Decimal("100.00"), Decimal("100.01"), 80)
    assert over.status == "exceeded"
    assert over.remaining == Decimal("-0.01")


def test_zero_budget_is_safe():
    empty = evaluate(Decimal("0.00"), Decimal("0.00"), 80)
    assert empty.status == "within"
    assert empty.percent_used is None
    spent = evaluate(Decimal("0.00"), Decimal("5.00"), 80)
    assert spent.status == "exceeded"
    assert spent.percent_used is None


def test_custom_threshold():
    assert evaluate(Decimal("1000"), Decimal("500"), 50).status == "nearing"
    assert evaluate(Decimal("1000"), Decimal("499.99"), 50).status == "within"


def test_month_round_trip():
    assert parse_month("2026-02") == date(2026, 2, 1)
    assert format_month(date(2026, 2, 1)) == "2026-02"
