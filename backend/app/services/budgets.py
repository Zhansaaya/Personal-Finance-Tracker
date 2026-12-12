"""Budget rules.

* A budget belongs to a calendar month (stored as the 1st) and either one expense
  category or, with no category, the whole month (overall budget).
* Spending = sum of ``expense`` transactions in the user's base currency whose
  ``transaction_date`` falls in that month. Income is never counted; there are no
  transfers or pending statuses in this version, so every stored expense counts.
* Status: ``exceeded`` when spent > amount; ``nearing`` when spent reaches the warning
  threshold (default 80 %) — including exactly 100 %; otherwise ``within``.
* A zero budget has an undefined percentage; any spending against it is ``exceeded``.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from app.services.money import CENT, percent


@dataclass(frozen=True)
class BudgetState:
    remaining: Decimal
    percent_used: Decimal | None
    status: str


def evaluate(amount: Decimal, spent: Decimal, warn_threshold_pct: int) -> BudgetState:
    remaining = (amount - spent).quantize(CENT)
    pct = percent(spent, amount)
    if spent > amount:
        status = "exceeded"
    elif amount > 0 and spent * 100 >= amount * warn_threshold_pct:
        status = "nearing"
    else:
        status = "within"
    return BudgetState(remaining=remaining, percent_used=pct, status=status)


def parse_month(value: str) -> date:
    year, month = value.split("-")
    return date(int(year), int(month), 1)


def format_month(value: date) -> str:
    return f"{value.year:04d}-{value.month:02d}"
