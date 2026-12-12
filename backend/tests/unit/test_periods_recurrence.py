from datetime import UTC, date, datetime

import pytest

from app.services.periods import (
    Period,
    add_months,
    current_month,
    iter_buckets,
    month_period,
    today_in_timezone,
)
from app.services.recurrence import Schedule


def test_month_period_handles_leap_years():
    assert month_period(2024, 2) == Period(date(2024, 2, 1), date(2024, 2, 29))
    assert month_period(2026, 2) == Period(date(2026, 2, 1), date(2026, 2, 28))
    assert month_period(2026, 12).end == date(2026, 12, 31)


def test_previous_period_for_full_month_and_custom_range():
    october = month_period(2026, 10)
    assert october.previous() == month_period(2026, 9)  # 31 days -> 30 days
    january = month_period(2027, 1)
    assert january.previous() == month_period(2026, 12)  # year boundary
    march = month_period(2026, 3)
    assert march.previous() == month_period(2026, 2)
    custom = Period(date(2026, 10, 10), date(2026, 10, 19))
    assert custom.previous() == Period(date(2026, 9, 30), date(2026, 10, 9))
    assert custom.previous().days == custom.days


def test_period_rejects_inverted_range():
    with pytest.raises(ValueError):
        Period(date(2026, 1, 2), date(2026, 1, 1))


def test_today_depends_on_user_time_zone():
    instant = datetime(2026, 10, 31, 20, 30, tzinfo=UTC)
    assert today_in_timezone("UTC", instant) == date(2026, 10, 31)
    # 20:30 UTC is already 01:30 on Nov 1 in Almaty (UTC+5).
    assert today_in_timezone("Asia/Almaty", instant) == date(2026, 11, 1)
    assert current_month("Asia/Almaty", instant) == month_period(2026, 11)
    assert current_month("America/New_York", instant) == month_period(2026, 10)
    new_year = datetime(2026, 12, 31, 19, 5, tzinfo=UTC)
    assert current_month("Asia/Tashkent", new_year) == month_period(2027, 1)


def test_add_months_clamps_month_end():
    assert add_months(date(2026, 1, 31), 1) == date(2026, 2, 28)
    assert add_months(date(2024, 1, 31), 1) == date(2024, 2, 29)
    assert add_months(date(2026, 12, 15), 1) == date(2027, 1, 15)
    assert add_months(date(2026, 2, 28), 1, anchor_day=31) == date(2026, 3, 31)


def test_buckets_cover_period_without_gaps():
    period = Period(date(2026, 1, 15), date(2026, 4, 10))
    months = iter_buckets(period, "month")
    assert [b.start for b in months] == [
        date(2026, 1, 15),
        date(2026, 2, 1),
        date(2026, 3, 1),
        date(2026, 4, 1),
    ]
    assert months[-1].end == date(2026, 4, 10)
    weeks = iter_buckets(Period(date(2026, 10, 1), date(2026, 10, 31)), "week")
    assert weeks[0] == Period(date(2026, 10, 1), date(2026, 10, 4))  # Thu..Sun
    assert sum(b.days for b in weeks) == 31


def test_monthly_schedule_from_month_end_does_not_drift():
    schedule = Schedule(date(2026, 1, 31), "monthly")
    got = list(schedule.between(date(2026, 1, 1), date(2026, 6, 30)))
    assert got == [
        date(2026, 1, 31),
        date(2026, 2, 28),
        date(2026, 3, 31),
        date(2026, 4, 30),
        date(2026, 5, 31),
        date(2026, 6, 30),
    ]


def test_yearly_schedule_on_leap_day():
    schedule = Schedule(date(2024, 2, 29), "yearly")
    got = list(schedule.between(date(2024, 1, 1), date(2028, 12, 31)))
    assert got == [
        date(2024, 2, 29),
        date(2025, 2, 28),
        date(2026, 2, 28),
        date(2027, 2, 28),
        date(2028, 2, 29),
    ]


def test_schedule_respects_end_date_and_interval():
    schedule = Schedule(date(2026, 10, 1), "weekly", interval=2, end_date=date(2026, 11, 5))
    assert list(schedule.between(date(2026, 1, 1), date(2027, 1, 1))) == [
        date(2026, 10, 1),
        date(2026, 10, 15),
        date(2026, 10, 29),
    ]
    assert schedule.first_on_or_after(date(2026, 10, 30)) is None
    assert schedule.next_after(date(2026, 10, 1)) == date(2026, 10, 15)


def test_first_on_or_after_never_returns_past_dates():
    schedule = Schedule(date(2020, 3, 15), "monthly")
    assert schedule.first_on_or_after(date(2026, 10, 25)) == date(2026, 11, 15)
    assert schedule.first_on_or_after(date(2026, 10, 15)) == date(2026, 10, 15)
    daily = Schedule(date(2026, 10, 1), "daily", interval=3)
    assert daily.first_on_or_after(date(2026, 10, 5)) == date(2026, 10, 7)
