"""What all request and response bodies of ``/api/v1`` have in common."""

from datetime import datetime, timezone
from typing import Annotated

from pydantic import BaseModel, ConfigDict, PlainSerializer
from pydantic.alias_generators import to_camel


def _to_iso(value: datetime) -> str:
    """Such as 2026-01-31T09:30:00.000Z, exactly as JavaScript writes it."""
    # SQLite returns times without their zone. A browser would read those as local time.
    value = value if value.tzinfo else value.replace(tzinfo=timezone.utc)
    text = value.astimezone(timezone.utc).isoformat(timespec="milliseconds")
    return text.replace("+00:00", "Z")


Timestamp = Annotated[datetime, PlainSerializer(_to_iso, return_type=str)]


class Schema(BaseModel):
    """Written in snake_case here, and sent and received in camelCase."""

    model_config = ConfigDict(
        alias_generator=to_camel,
        validate_by_name=True,
        from_attributes=True,
        extra="forbid",
    )
