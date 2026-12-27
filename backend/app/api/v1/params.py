"""Path and query parameters that several routes share."""

import uuid
from typing import Annotated, Any

from fastapi import Path, Query
from pydantic import BeforeValidator

Version = Annotated[int, Path(ge=1, le=2**31 - 1)]


def _id_or_none(value: Any) -> uuid.UUID | None:
    try:
        return uuid.UUID(value) if value else None
    except ValueError:
        return None


# The frontend passes on whatever is in the page's address, so anything else counts as none.
MethodologyId = Annotated[
    uuid.UUID | None, BeforeValidator(_id_or_none), Query(alias="methodologyId")
]
