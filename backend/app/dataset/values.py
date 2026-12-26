"""Recognises what a single value looks like. Never changes the value."""

import datetime as dt
import re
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
_AFTER_DATE = rf"(?:[T ]{_CLOCK}(?: ?[AaPp][Mm])?(?:Z|[+-][0-9]{{2}}:?[0-9]{{2}})?)?"
_YEAR_FIRST = re.compile(
    rf"([0-9]{{4}})([-/.])([0-9]{{1,2}})\2([0-9]{{1,2}}){_AFTER_DATE}"
)
_YEAR_LAST = re.compile(
    rf"([0-9]{{1,2}})([-/.])([0-9]{{1,2}})\2([0-9]{{4}}|[0-9]{{2}}){_AFTER_DATE}"
)
_NAMED_MONTH = re.compile(
    rf"([0-9]{{1,2}})[- ]([A-Za-z]{{3,9}})[- ]([0-9]{{4}}|[0-9]{{2}}){_AFTER_DATE}"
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


def _classify_date(text: str) -> tuple[Kind, Clue | None]:
    if match := _YEAR_FIRST.fullmatch(text):
        if _is_date(match[1], match[3], match[4]):
            return Kind.DATE, None
    elif match := _NAMED_MONTH.fullmatch(text):
        name = match[2].lower()
        month = next((n for n, m in enumerate(_MONTHS, 1) if m.startswith(name)), 0)
        if _is_date(match[3], month, match[1]):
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
