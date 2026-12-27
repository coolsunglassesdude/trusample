import uuid

import pytest
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from app.activity.log import record_activity
from app.database.models import ActivityEvent, ActivityType


def record(session, project_id):
    record_activity(
        session,
        project_id,
        ActivityType.DOCUMENT_UPLOADED,
        subject="plan.pdf",
        user_id="alice",
    )


def test_an_event_is_saved_with_its_change_or_not_at_all(env):
    with env.app.state.session_factory() as session:
        record(session, env.project_id)
        session.rollback()
        assert session.scalars(select(ActivityEvent)).all() == []

        record(session, env.project_id)
        session.commit()
        [event] = session.scalars(select(ActivityEvent)).all()
    assert (event.project_id, event.type.value, event.subject, event.user_id) == (
        env.project_id, "document_uploaded", "plan.pdf", "alice",
    )  # fmt: skip
    assert event.occurred_at


def test_an_event_needs_an_existing_project(env):
    with env.app.state.session_factory() as session:
        record(session, uuid.uuid4())
        with pytest.raises(IntegrityError):
            session.commit()


def test_types_are_those_of_the_frontend():
    # ACTIVITY_TYPES in the frontend's src/types/activity.ts
    assert [activity_type.value for activity_type in ActivityType] == [
        "project_created",
        "project_updated",
        "experiment_added",
        "document_uploaded",
        "document_deleted",
        "methodology_verified",
        "dataset_registered",
        "validation_completed",
        "validation_failed",
        "explanations_requested",
        "report_generated",
    ]
