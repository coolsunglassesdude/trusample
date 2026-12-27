"""Builds the issue report of a validation run.

The report is worked out from the stored findings whenever it is read. Finished runs
never change, so the same run always gives the same report.
"""

import logging
import uuid
from dataclasses import dataclass

from sqlalchemy.orm import Session

from app.config import Settings
from app.database.models import RunStatus, Severity
from app.dataset.service import DatasetService, DatasetView
from app.ingestion.storage import OriginalStorage
from app.issues.consolidation import (
    ConsolidatedIssue,
    InvalidFindingsError,
    consolidate,
    count_severities,
)
from app.project_brain.errors import ConflictError
from app.validation.service import RunView, ValidationService

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class IssueReport:
    run: RunView
    dataset: DatasetView
    issues: list[ConsolidatedIssue]  # most severe first
    totals: dict[Severity, int]  # of ``issues``; the run counts single findings


class IssueReportService:
    """Callers must already have checked access to the project."""

    def __init__(self, session: Session, storage: OriginalStorage, settings: Settings):
        self._validation = ValidationService(session, storage, settings)
        self._datasets = DatasetService(session, storage, settings)

    def get(self, project_id: uuid.UUID, run_id: uuid.UUID) -> IssueReport:
        view = self._validation.get_run(project_id, run_id)
        run = view.run
        if run.status is not RunStatus.COMPLETED:
            # An empty report would look as if no problems were found.
            raise ConflictError(
                "run_not_completed", "Only a completed validation run has a report."
            )
        try:
            findings, _ = self._validation.list_issues(project_id, run_id)
            issues = consolidate(run, findings)
        # LookupError: the database holds a severity or source that is not known.
        except (InvalidFindingsError, LookupError) as error:
            logger.error("Report failed run=%s error=%s", run_id, type(error).__name__)
            raise ConflictError(
                "invalid_findings",
                "The stored findings of this run are damaged. Run the validation again.",
            ) from error
        return IssueReport(
            run=view,
            dataset=self._datasets.get(project_id, run.dataset_id),
            issues=issues,
            totals=count_severities(issues),
        )
