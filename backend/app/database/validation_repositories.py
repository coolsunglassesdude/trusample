"""Database access for validation runs. As elsewhere, the service commits."""

import uuid
from collections.abc import Sequence

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.database.models import MethodologyVersion, ValidationIssue, ValidationRun


class ValidationRepository:
    def __init__(self, session: Session):
        self._session = session

    def add(self, *items: ValidationRun | ValidationIssue) -> None:
        self._session.add_all(items)

    def get_run(self, project_id: uuid.UUID, run_id: uuid.UUID) -> ValidationRun | None:
        run = self._session.get(ValidationRun, run_id)
        return run if run and run.project_id == project_id else None

    def list_runs(
        self, dataset_id: uuid.UUID, *, limit: int, offset: int
    ) -> tuple[Sequence[ValidationRun], int]:
        """Return one page, newest first, and the total number."""
        of_dataset = ValidationRun.dataset_id == dataset_id
        runs = self._session.scalars(
            select(ValidationRun)
            .where(of_dataset)
            .order_by(ValidationRun.created_at.desc(), ValidationRun.id)
            .limit(limit)
            .offset(offset)
        ).all()
        total = self._session.scalar(
            select(func.count()).select_from(ValidationRun).where(of_dataset)
        )
        return runs, total or 0

    def methodology_numbers(
        self, runs: Sequence[ValidationRun]
    ) -> dict[uuid.UUID, int]:
        """Map the IDs of the methodology versions used to their numbers."""
        ids = {run.methodology_version_id for run in runs} - {None}
        rows = self._session.execute(
            select(MethodologyVersion.id, MethodologyVersion.version).where(
                MethodologyVersion.id.in_(ids)
            )
        )
        return {version_id: number for version_id, number in rows}

    def list_issues(
        self, run_id: uuid.UUID, *, limit: int | None, offset: int
    ) -> tuple[Sequence[ValidationIssue], int]:
        """Return one page, most severe first, and the total number."""
        in_run = ValidationIssue.run_id == run_id
        issues = self._session.scalars(
            select(ValidationIssue)
            .where(in_run)
            .order_by(ValidationIssue.position)
            .limit(limit)
            .offset(offset)
        ).all()
        total = self._session.scalar(
            select(func.count()).select_from(ValidationIssue).where(in_run)
        )
        return issues, total or 0

    def get_issue(
        self, run_id: uuid.UUID, issue_id: uuid.UUID
    ) -> ValidationIssue | None:
        issue = self._session.get(ValidationIssue, issue_id)
        return issue if issue and issue.run_id == run_id else None
