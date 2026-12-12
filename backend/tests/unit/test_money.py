from decimal import Decimal

import pytest

from app.services.money import AmountError, change, money_sum, parse_amount, percent, to_money


def test_decimal_sum_is_exact():
    # 0.1 + 0.2 != 0.3 in binary floating point; Decimal must be exact.
    assert money_sum([Decimal("0.10"), Decimal("0.20")]) == Decimal("0.30")
    assert money_sum([Decimal("0.01")] * 1000) == Decimal("10.00")


def test_to_money_rejects_extra_precision_instead_of_rounding():
    assert to_money("10.5") == Decimal("10.50")
    assert to_money(7) == Decimal("7.00")
    with pytest.raises(AmountError):
        to_money("10.005")
    with pytest.raises(AmountError):
        to_money("NaN")
    with pytest.raises(AmountError):
        to_money("1000000000000.00")


def test_percent_rounds_half_up_and_handles_zero():
    assert percent(Decimal("1"), Decimal("3")) == Decimal("33.3")
    assert percent(Decimal("2"), Decimal("3")) == Decimal("66.7")
    assert percent(Decimal("0.5"), Decimal("1000")) == Decimal("0.1")  # 0.05 -> 0.1
    assert percent(Decimal("0.4"), Decimal("1000")) == Decimal("0.0")
    assert percent(Decimal("5"), Decimal("0")) is None
    assert percent(Decimal("0"), Decimal("0")) is None


def test_change_with_zero_previous_is_undefined_percent():
    result = change(Decimal("100.00"), Decimal("0.00"))
    assert result["absolute"] == Decimal("100.00")
    assert result["percent"] is None
    assert result["direction"] == "up"
    assert change(Decimal("0"), Decimal("0"))["direction"] == "flat"
    down = change(Decimal("75.00"), Decimal("100.00"))
    assert down["percent"] == Decimal("-25.0")
    assert down["direction"] == "down"
    # Negative previous values (net cash flow) use the magnitude as denominator.
    assert change(Decimal("50"), Decimal("-100"))["percent"] == Decimal("150.0")


@pytest.mark.parametrize(
    ("raw", "sep", "expected"),
    [
        ("1234.50", ".", "1234.50"),
        ("1,234.50", ".", "1234.50"),
        ("1 234,50", ",", "1234.50"),
        ("1.234,50", ",", "1234.50"),
        ("-12.30", ".", "-12.30"),
        ("(12.30)", ".", "-12.30"),
        ("+5", ".", "5.00"),
        ("1 000", ".", "1000.00"),
    ],
)
def test_parse_amount_formats(raw, sep, expected):
    assert parse_amount(raw, sep) == Decimal(expected)


@pytest.mark.parametrize("raw", ["", "abc", "12.3.4", "1,23.00", "$12", "12.345", "1e5", "."])
def test_parse_amount_rejects_malformed(raw):
    with pytest.raises(AmountError):
        parse_amount(raw, ".")
