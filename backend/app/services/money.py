"""Exact money helpers. Every monetary value is a ``Decimal`` with two fraction digits.

Policy (documented in README):
* Stored amounts are NUMERIC(14,2). Inputs with more than two fraction digits are
  rejected rather than silently rounded.
* Percentages are rounded half-up to one decimal place for display.
* A percentage with a zero denominator is undefined and returned as ``None``.
"""

from __future__ import annotations

import re
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation

CENT = Decimal("0.01")
TENTH = Decimal("0.1")
ZERO = Decimal("0.00")
MAX_AMOUNT = Decimal("999999999999.99")  # fits NUMERIC(14,2)


class AmountError(ValueError):
    pass


def to_money(value: Decimal | int | str) -> Decimal:
    """Normalise to two decimal places. Raises if precision would be lost."""
    try:
        dec = value if isinstance(value, Decimal) else Decimal(str(value))
    except InvalidOperation as exc:
        raise AmountError("Amount is not a valid number") from exc
    if not dec.is_finite():
        raise AmountError("Amount must be a finite number")
    quantized = dec.quantize(CENT)
    if quantized != dec:
        raise AmountError("Amount must have at most two decimal places")
    if abs(quantized) > MAX_AMOUNT:
        raise AmountError("Amount is too large")
    return quantized


def money_sum(values: list[Decimal]) -> Decimal:
    total = ZERO
    for v in values:
        total += v
    return total.quantize(CENT)


def percent(part: Decimal, whole: Decimal) -> Decimal | None:
    """part / whole * 100, rounded half-up to 0.1. ``None`` when whole is zero."""
    if whole == 0:
        return None
    return (part * Decimal(100) / whole).quantize(TENTH, rounding=ROUND_HALF_UP)


def change(current: Decimal, previous: Decimal) -> dict[str, Decimal | str | None]:
    """Absolute and relative change. Percent is undefined when previous is zero."""
    absolute = (current - previous).quantize(CENT)
    if absolute > 0:
        direction = "up"
    elif absolute < 0:
        direction = "down"
    else:
        direction = "flat"
    pct: Decimal | None
    if previous == 0:
        pct = None
    else:
        pct = (absolute * Decimal(100) / abs(previous)).quantize(TENTH, rounding=ROUND_HALF_UP)
    return {"absolute": absolute, "percent": pct, "direction": direction}


_AMOUNT_CLEAN = re.compile(r"[\s  ]")


def parse_amount(raw: str, decimal_separator: str = ".") -> Decimal:
    """Parse a human/CSV amount such as ``"1 234,50"``, ``"-1,234.50"`` or ``"(12.00)"``.

    ``decimal_separator`` is ``"."`` or ``","``; the other character is treated as a
    thousands separator. Currency symbols and codes are not accepted (they would hide
    mixed-currency files).
    """
    if decimal_separator not in (".", ","):
        raise AmountError("Unsupported decimal separator")
    text = _AMOUNT_CLEAN.sub("", raw or "")
    if not text:
        raise AmountError("Amount is empty")
    negative = False
    if text.startswith("(") and text.endswith(")"):
        negative, text = True, text[1:-1]
    if text.startswith(("-", "−")):
        negative, text = True, text[1:]
    elif text.startswith("+"):
        text = text[1:]
    thousands = "," if decimal_separator == "." else "."
    if not re.fullmatch(r"[0-9.,]+", text):
        raise AmountError(f"Amount '{raw}' contains invalid characters")
    if text.count(decimal_separator) > 1:
        raise AmountError(f"Amount '{raw}' has more than one decimal separator")
    if thousands in text:
        integer_part = text.split(decimal_separator)[0]
        groups = integer_part.split(thousands)
        if any(len(g) != 3 for g in groups[1:]) or not groups[0] or len(groups[0]) > 3:
            raise AmountError(f"Amount '{raw}' has misplaced thousands separators")
        text = text.replace(thousands, "")
    text = text.replace(decimal_separator, ".")
    if text.startswith(".") or text.endswith("."):
        raise AmountError(f"Amount '{raw}' is malformed")
    value = to_money(Decimal(text))
    return -value if negative else value
