"""Records what happened in a project, for the activity lists."""

import uuid
from datetime import datetime

from sqlalchemy.orm import Session

from app.database.models import ActivityEvent, ActivityType, utc_now


def record_activity(
    session: Session,
    project_id: uuid.UUID,
    type: ActivityType,
    *,
    subject: str,
    user_id: str,
    occurred_at: datetime | None = None,
) -> None:
    """Add an event without committing. ``occurred_at`` is now, unless it is given.

    Call it in the transaction of the change itself, so that both are saved or neither.
    """
    session.add(
        ActivityEvent(
            project_id=project_id,
            type=type,
            subject=subject,
            user_id=user_id,
            occurred_at=occurred_at or utc_now(),
        )
    )
