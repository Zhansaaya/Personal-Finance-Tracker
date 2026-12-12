"""Pure recurrence schedule calculations (no database access).

Every occurrence is computed directly from the rule's start date as occurrence *n*,
never by repeatedly adding to the previous occurrence. That avoids drift: a rule that
starts on Jan 31 yields Feb 28 (or 29), Mar 31, Apr 30, ... and a yearly rule that
starts on Feb 29 yields Feb 28 in non-leap years and Feb 29 again in leap years.
"""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import dataclass
from datetime import date, timedelta

from app.services.periods import add_months

FREQUENCIES = ("daily", "weekly", "monthly", "yearly")


@dataclass(frozen=True)
class Schedule:
    start_date: date
    frequency: str
    interval: int = 1
    end_date: date | None = None

    def __post_init__(self) -> None:
        if self.frequency not in FREQUENCIES:
            raise ValueError(f"Unknown frequency {self.frequency}")
        if self.interval < 1:
            raise ValueError("Interval must be at least 1")
        if self.end_date is not None and self.end_date < self.start_date:
            raise ValueError("End date must not be before start date")

    def nth(self, n: int) -> date:
        if n < 0:
            raise ValueError("n must be non-negative")
        step = n * self.interval
        if self.frequency == "daily":
            return self.start_date + timedelta(days=step)
        if self.frequency == "weekly":
            return self.start_date + timedelta(weeks=step)
        if self.frequency == "monthly":
            return add_months(self.start_date, step, anchor_day=self.start_date.day)
        return add_months(self.start_date, 12 * step, anchor_day=self.start_date.day)

    def _index_on_or_after(self, d: date) -> int:
        if d <= self.start_date:
            return 0
        if self.frequency in ("daily", "weekly"):
            unit = self.interval * (1 if self.frequency == "daily" else 7)
            delta = (d - self.start_date).days
            return -(-delta // unit)  # ceiling division
        months_per_step = self.interval * (1 if self.frequency == "monthly" else 12)
        months = (d.year - self.start_date.year) * 12 + (d.month - self.start_date.month)
        n = max(0, months // months_per_step - 1)
        while self.nth(n) < d:
            n += 1
        return n

    def first_on_or_after(self, d: date) -> date | None:
        """First occurrence on or after ``d`` that is within the end date, else None."""
        occurrence = self.nth(self._index_on_or_after(d))
        if self.end_date is not None and occurrence > self.end_date:
            return None
        return occurrence

    def between(self, start: date, end: date, limit: int = 1000) -> Iterator[date]:
        """Occurrences in the inclusive range [start, end], respecting the end date."""
        n = self._index_on_or_after(start)
        produced = 0
        while produced < limit:
            occurrence = self.nth(n)
            if occurrence > end or (self.end_date is not None and occurrence > self.end_date):
                return
            yield occurrence
            produced += 1
            n += 1

    def next_after(self, d: date) -> date | None:
        return self.first_on_or_after(d + timedelta(days=1))
