"""What the request and response bodies of ``/api/v1`` have in common."""

import re
from datetime import datetime, timezone
from typing import Annotated, Any

from pydantic import (
    AfterValidator,
    BaseModel,
    ConfigDict,
    PlainSerializer,
    StringConstraints,
)
from pydantic.alias_generators import to_camel

# Control characters except tabs and line breaks, and unpaired surrogates. Databases may
# refuse them, and nobody types them on purpose.
_UNSTORABLE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f\ud800-\udfff]")


def _to_iso(value: datetime) -> str:
    """Such as 2026-01-31T09:30:00.000Z, exactly as JavaScript writes it."""
    # SQLite returns times without their zone. A browser would read those as local time.
    value = value if value.tzinfo else value.replace(tzinfo=timezone.utc)
    text = value.astimezone(timezone.utc).isoformat(timespec="milliseconds")
    return text.replace("+00:00", "Z")


Timestamp = Annotated[datetime, PlainSerializer(_to_iso, return_type=str)]


def _check_text(value: str) -> str:
    if _UNSTORABLE.search(value):
        raise ValueError("The text has characters that can't be stored.")
    return value


def _check_name(value: str) -> str:
    if not value:
        raise ValueError("Enter a name.")
    return value


def _check_line(value: str) -> str:
    if re.search(r"[\t\r\n]", value):
        raise ValueError("Write the name on one line.")
    return value


# The limits are those of the frontend's input fields.
def text_up_to(length: int) -> Any:
    """Text without the spaces around it, no longer than ``length``."""
    limits = StringConstraints(strip_whitespace=True, max_length=length)
    return Annotated[str, limits, AfterValidator(_check_text)]


OneLine = Annotated[text_up_to(120), AfterValidator(_check_line)]
Name = Annotated[OneLine, AfterValidator(_check_name)]


class Schema(BaseModel):
    """Written in snake_case here, and sent and received in camelCase."""

    model_config = ConfigDict(
        alias_generator=to_camel,
        validate_by_name=True,
        from_attributes=True,
        extra="forbid",
    )
