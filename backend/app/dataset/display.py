"""Makes single values safe to show in a response."""

import datetime as dt
from typing import Any

from app.dataset.reading import FORMULA_WITHOUT_RESULT

MAX_TEXT_LENGTH = 500

Displayed = str | int | float | bool | None


def displayable(value: Any) -> Displayed:
    if value is FORMULA_WITHOUT_RESULT:
        return None
    if isinstance(value, (dt.date, dt.time)):
        return value.isoformat()
    if value is None or isinstance(value, (int, float, bool)):
        return value
    return str(value)[:MAX_TEXT_LENGTH]


def as_text(value: Any) -> str | None:
    """The whole value as text, and None if it is blank."""
    if value is None or value is FORMULA_WITHOUT_RESULT:
        return None
    if isinstance(value, str):
        return value if value.strip() else None
    if isinstance(value, bool):
        return str(value).upper()  # as Excel shows it
    if isinstance(value, dt.datetime) and value.time() == dt.time():
        return value.date().isoformat()  # Excel stores every date with a time
    if isinstance(value, (dt.date, dt.time)):
        return value.isoformat()
    return str(value)


def is_shortened(value: Any) -> bool:
    return isinstance(value, str) and len(value) > MAX_TEXT_LENGTH
