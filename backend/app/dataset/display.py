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


def is_shortened(value: Any) -> bool:
    return isinstance(value, str) and len(value) > MAX_TEXT_LENGTH
