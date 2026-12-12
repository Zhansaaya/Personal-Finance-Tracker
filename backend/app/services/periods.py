"""Reporting periods.

Date policy (documented in README):
* Transactions carry a calendar ``DATE`` with no time component, so they never shift
  between days when viewed from a different time zone.
* A period is an inclusive ``[start, end]`` pair of dates. A month is the 1st through
  the last day of that month. The same rules are used by the API, charts, summaries,
  budgets and exports.
* "Today" and "the current month" are evaluated in the user's configured time zone.
"""

from __future__ import annotations

import calendar
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from zoneinfo import ZoneInfo


@dataclass(frozen=True)
class Period:
    start: date
    end: date

    def __post_init__(self) -> None:
        if self.end < self.start:
            raise ValueError("Period end must not be before start")

    @property
    def days(self) -> int:
        return (self.end - self.start).days + 1

    @property
    def is_full_month(self) -> bool:
        return (
            self.start.day == 1
            and self.start.year == self.end.year
            and self.start.month == self.end.month
            and self.end.day == days_in_month(self.end.year, self.end.month)
        )

    def previous(self) -> Period:
        """The corresponding previous period.

        A full calendar month maps to the full previous month (so October 1-31 compares
        with September 1-30). Any other range maps to the range of equal length that
        ends the day before ``start``.
        """
        if self.is_full_month:
            prev_last = self.start - timedelta(days=1)
            return month_period(prev_last.year, prev_last.month)
        prev_end = self.start - timedelta(days=1)
        return Period(prev_end - timedelta(days=self.days - 1), prev_end)


def days_in_month(year: int, month: int) -> int:
    return calendar.monthrange(year, month)[1]


def month_period(year: int, month: int) -> Period:
    return Period(date(year, month, 1), date(year, month, days_in_month(year, month)))


def month_start(d: date) -> date:
    return d.replace(day=1)


def add_months(d: date, months: int, anchor_day: int | None = None) -> date:
    """Add months, clamping to the month's last day (Jan 31 + 1 month = Feb 28/29)."""
    total = d.year * 12 + (d.month - 1) + months
    year, month = divmod(total, 12)
    month += 1
    day = min(anchor_day or d.day, days_in_month(year, month))
    return date(year, month, day)


def today_in_timezone(tz_name: str, now: datetime | None = None) -> date:
    current = now or datetime.now(UTC)
    if current.tzinfo is None:
        raise ValueError("now must be timezone-aware")
    return current.astimezone(ZoneInfo(tz_name)).date()


def current_month(tz_name: str, now: datetime | None = None) -> Period:
    today = today_in_timezone(tz_name, now)
    return month_period(today.year, today.month)


def iter_buckets(period: Period, granularity: str) -> list[Period]:
    """Split a period into day/week/month buckets, clipped to the period bounds.

    Weeks start on Monday (ISO).
    """
    buckets: list[Period] = []
    cursor = period.start
    while cursor <= period.end:
        if granularity == "day":
            end = cursor
        elif granularity == "week":
            end = cursor + timedelta(days=6 - cursor.weekday())
        elif granularity == "month":
            end = date(cursor.year, cursor.month, days_in_month(cursor.year, cursor.month))
        else:
            raise ValueError(f"Unknown granularity {granularity}")
        end = min(end, period.end)
        buckets.append(Period(cursor, end))
        cursor = end + timedelta(days=1)
    return buckets


def bucket_key(d: date, granularity: str) -> date:
    if granularity == "day":
        return d
    if granularity == "week":
        return d - timedelta(days=d.weekday())
    if granularity == "month":
        return d.replace(day=1)
    raise ValueError(f"Unknown granularity {granularity}")
