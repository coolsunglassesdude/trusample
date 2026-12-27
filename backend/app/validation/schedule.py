"""Date arithmetic for measurement intervals and durations."""

import calendar
import datetime as dt

_SECONDS = {"second": 1, "minute": 60, "hour": 3600, "day": 86400, "week": 604800}
_MONTHS = {"month": 1, "year": 12}
DAY = dt.timedelta(days=1)
# "One month after 31 January" can fall on several days.
_MONTH_END_LEEWAY = dt.timedelta(days=3)


def later(start: dt.datetime, amount: float, unit: str) -> dt.datetime | None:
    """The moment ``amount`` units after ``start``; None if that is not defined.

    Months and years follow the calendar, so only whole numbers of months work.
    """
    try:
        if unit in _SECONDS:
            return start + dt.timedelta(seconds=amount * _SECONDS[unit])
        months = amount * _MONTHS[unit]
        if months != int(months):
            return None
        index = start.year * 12 + start.month - 1 + int(months)
        year, month = divmod(index, 12)
        last_day = calendar.monthrange(year, month + 1)[1]
        return start.replace(year=year, month=month + 1, day=min(start.day, last_day))
    except (ValueError, OverflowError):  # outside the years that Python supports
        return None


def month_end_leeway(unit: str, *dates: dt.datetime) -> dt.timedelta:
    is_month_end = any(
        date.day == calendar.monthrange(date.year, date.month)[1] for date in dates
    )
    return _MONTH_END_LEEWAY if unit in _MONTHS and is_month_end else dt.timedelta()


def is_shorter_than_a_day(amount: float, unit: str) -> bool:
    return unit in _SECONDS and amount * _SECONDS[unit] < _SECONDS["day"]


def in_whole_days(unit: str) -> bool:
    return unit not in ("second", "minute", "hour")


def describe(gap: dt.timedelta) -> str:
    """Such as "3 days" or "1 day, 2:30:00"."""
    return str(gap).removesuffix(", 0:00:00")
