"""Recognises what a single value looks like, and reads numbers and dates."""

import datetime as dt
import re
from dataclasses import dataclass
from enum import Enum
from typing import Any


class Kind(str, Enum):
    NUMBER = "number"
    DATE = "date"
    TIME = "time"
    BOOLEAN = "boolean"  # only Excel's own TRUE/FALSE; the word "true" is text
    TEXT = "text"


class Clue(Enum):
    """Something about a value that matters for its whole column."""

    DAY_FIRST = 1  # 25/12/2026
    MONTH_FIRST = 2  # 12/25/2026
    UNCLEAR_ORDER = 3  # 03/04/2026
    COMMA_NUMBER = 4  # 12,5 or 1,234


# Longer values are text, which also keeps pattern matching fast.
_MAX_LENGTH = 40
_NUMBER = re.compile(r"[+-]?(?:[0-9]+\.?[0-9]*|\.[0-9]+)(?:[eE][+-]?[0-9]+)?")
_COMMA_NUMBER = re.compile(r"[+-]?[0-9.]*,[0-9.,]*")
_CLOCK = r"[0-9]{1,2}:[0-9]{2}(?::[0-9]{2}(?:\.[0-9]+)?)?"
_TIME = re.compile(rf"{_CLOCK}(?: ?[AaPp][Mm])?")
_AFTER_DATE = (
    rf"(?:[T ](?P<time>{_CLOCK}(?: ?[AaPp][Mm])?(?:Z|[+-][0-9]{{2}}:?[0-9]{{2}})?))?"
)
_YEAR_FIRST = re.compile(
    rf"([0-9]{{4}})([-/.])([0-9]{{1,2}})\2([0-9]{{1,2}}){_AFTER_DATE}"
)
_YEAR_LAST = re.compile(
    rf"([0-9]{{1,2}})([-/.])([0-9]{{1,2}})\2([0-9]{{4}}|[0-9]{{2}}){_AFTER_DATE}"
)
_NAMED_MONTH = re.compile(
    rf"([0-9]{{1,2}})[- ]([A-Za-z]{{3,9}})[- ]([0-9]{{4}}|[0-9]{{2}}){_AFTER_DATE}"
)
_TIME_PARTS = re.compile(
    r"(?P<hour>[0-9]{1,2}):(?P<minute>[0-9]{2})"
    r"(?::(?P<second>[0-9]{2})(?:\.(?P<fraction>[0-9]+))?)?"
    r"(?: ?(?P<half>[AaPp][Mm]))?(?P<zone>Z|[+-][0-9]{2}:?[0-9]{2})?"
)
_MONTHS = (
    "january", "february", "march", "april", "may", "june", "july", "august",
    "september", "october", "november", "december",
)  # fmt: skip


def classify(value: Any) -> tuple[Kind, Clue | None]:
    """Classify a value that is not blank."""
    if isinstance(value, str):
        return _classify_text(value.strip())
    if isinstance(value, bool):  # before numbers: bool is a kind of int
        return Kind.BOOLEAN, None
    if isinstance(value, (int, float)):
        return Kind.NUMBER, None
    if isinstance(value, dt.date):  # includes datetime
        return Kind.DATE, None
    if isinstance(value, (dt.time, dt.timedelta)):
        return Kind.TIME, None
    return Kind.TEXT, None


def _classify_text(text: str) -> tuple[Kind, Clue | None]:
    if len(text) > _MAX_LENGTH or not any("0" <= c <= "9" for c in text):
        return Kind.TEXT, None  # includes "NA", "None" and "nan"
    if _NUMBER.fullmatch(text):
        return Kind.NUMBER, None
    if _COMMA_NUMBER.fullmatch(text):
        # Could be a decimal or a thousands separator, so do not guess.
        return Kind.TEXT, Clue.COMMA_NUMBER
    if _TIME.fullmatch(text):
        return Kind.TIME, None
    return _classify_date(text)


@dataclass(frozen=True)
class ParsedDate:
    value: dt.datetime
    short_year: bool  # the year had two digits, so the century was assumed


def parse_number(text: str) -> int | float:
    """Read text that ``classify`` calls a number. May return infinity."""
    text = text.strip()
    return int(text) if text.lstrip("+-").isdigit() else float(text)


def parse_date(text: str, *, day_first: bool | None) -> ParsedDate | None:
    """Read text that ``classify`` calls a date.

    ``day_first`` settles dates like 03/04/2026. Returns None if the order is
    unclear and not given, or if the time is impossible.
    """
    text = text.strip()
    if match := _YEAR_FIRST.fullmatch(text):
        year, month, day = match[1], match[3], match[4]
    elif match := _NAMED_MONTH.fullmatch(text):
        year, month, day = match[3], _month_number(match[2]), match[1]
    elif match := _YEAR_LAST.fullmatch(text):
        first, second, year = match[1], match[3], match[4]
        if _is_date(year, second, first) and _is_date(year, first, second):
            if day_first is None and int(first) != int(second):
                return None
        else:
            day_first = _is_date(year, second, first)
        day, month = (first, second) if day_first else (second, first)
    else:
        return None

    short_year = len(year) == 2
    # The usual convention: 00-68 means 2000-2068, and 69-99 means 1969-1999.
    century = (2000 if int(year) < 69 else 1900) if short_year else 0
    try:
        date = dt.date(century + int(year), int(month), int(day))
        time = _parse_time(match["time"]) if match["time"] else dt.time()
    except ValueError:
        return None
    return ParsedDate(dt.datetime.combine(date, time), short_year)


def _parse_time(text: str) -> dt.time:
    """Raise ValueError if the time is impossible, such as 25:00."""
    parts = _TIME_PARTS.fullmatch(text)
    hour = int(parts["hour"])
    if half := parts["half"]:
        if not 1 <= hour <= 12:
            raise ValueError("impossible hour")
        hour = hour % 12 + (12 if half.lower() == "pm" else 0)
    zone = None
    if offset := parts["zone"]:
        zone = dt.timezone.utc
        if offset != "Z":
            digits = offset[1:].replace(":", "")
            delta = dt.timedelta(hours=int(digits[:2]), minutes=int(digits[2:]))
            zone = dt.timezone(-delta if offset[0] == "-" else delta)
    return dt.time(
        hour,
        int(parts["minute"]),
        int(parts["second"] or 0),
        int((parts["fraction"] or "0")[:6].ljust(6, "0")),
        tzinfo=zone,
    )


def _month_number(name: str) -> int:
    """Return 0 for anything that is not an English month or its short form."""
    name = name.lower()
    return next((n for n, m in enumerate(_MONTHS, 1) if m.startswith(name)), 0)


def _classify_date(text: str) -> tuple[Kind, Clue | None]:
    if match := _YEAR_FIRST.fullmatch(text):
        if _is_date(match[1], match[3], match[4]):
            return Kind.DATE, None
    elif match := _NAMED_MONTH.fullmatch(text):
        if _is_date(match[3], _month_number(match[2]), match[1]):
            return Kind.DATE, None
    elif match := _YEAR_LAST.fullmatch(text):
        first, second, year = match[1], match[3], match[4]
        day_first = _is_date(year, second, first)
        month_first = _is_date(year, first, second)
        if day_first and month_first:
            same = int(first) == int(second)
            return Kind.DATE, None if same else Clue.UNCLEAR_ORDER
        if day_first:
            return Kind.DATE, Clue.DAY_FIRST
        if month_first:
            return Kind.DATE, Clue.MONTH_FIRST
    return Kind.TEXT, None


def _is_date(year: str | int, month: str | int, day: str | int) -> bool:
    try:
        # A two-digit year is only checked for being a possible date.
        dt.date(int(year) if len(str(year)) == 4 else 2000 + int(year), int(month), int(day))
    except ValueError:
        return False
    return True
