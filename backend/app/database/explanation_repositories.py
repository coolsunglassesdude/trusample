"""Database access for explanations. As elsewhere, the service commits."""

import uuid
from collections.abc import Sequence
from datetime import datetime

from sqlalchemy import and_, delete, or_, select
from sqlalchemy.orm import Session

from app.database.models import ExplanationStatus, IssueExplanation


class ExplanationRepository:
    def __init__(self, session: Session):
        self._session = session

    def for_run(self, run_id: uuid.UUID) -> dict[uuid.UUID, IssueExplanation]:
        """Return the run's explanations by issue ID."""
        found = self._session.scalars(
            select(IssueExplanation)
            .where(IssueExplanation.run_id == run_id)
            .execution_options(populate_existing=True)
        )
        return {record.issue_id: record for record in found}

    def replace_unfinished(
        self, records: Sequence[IssueExplanation], *, abandoned_before: datetime
    ) -> None:
        """Add records in place of failed or abandoned ones for the same issues.

        If another request got there first, the unique issue ID makes this fail.
        """
        self._session.execute(
            delete(IssueExplanation)
            .where(
                IssueExplanation.issue_id.in_([record.issue_id for record in records]),
                or_(
                    IssueExplanation.status == ExplanationStatus.FAILED,
                    and_(
                        IssueExplanation.status == ExplanationStatus.PENDING,
                        IssueExplanation.created_at < abandoned_before,
                    ),
                ),
            )
            .execution_options(synchronize_session=False)
        )
        self._session.add_all(records)
