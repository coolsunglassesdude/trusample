"""Runs the checks on a dataset and records what they found.

Every run is a new record. The original file is only read, and nothing is corrected.
"""

import logging
import uuid
from collections.abc import Sequence
from dataclasses import dataclass

from sqlalchemy.orm import Session

from app.config import Settings
from app.database.models import (
    RunStatus,
    RunTrigger,
    Severity,
    ValidationIssue,
    ValidationRun,
    utc_now,
)
from app.database.validation_repositories import ValidationRepository
from app.dataset.mapping import MappingService, MappingView
from app.dataset.preparation import PreparationService
from app.dataset.service import DatasetService
from app.ingestion.storage import OriginalStorage
from app.project_brain.errors import BrainError, ConflictError, NotFoundError
from app.project_brain.methodology import MethodologyService, RequirementView
from app.project_brain.transactions import transaction
from app.validation.findings import RULE_SET_VERSION, CheckResult, Finding
from app.validation.general import run_general_checks
from app.validation.methodology import run_methodology_checks

# Log IDs, counts and exception types only: values and names may be sensitive.
logger = logging.getLogger(__name__)

_MOST_SEVERE_FIRST = [Severity.ERROR, Severity.WARNING, Severity.INFORMATION]


@dataclass(frozen=True)
class RunView:
    run: ValidationRun
    methodology_version: int | None


@dataclass(frozen=True)
class IssueView:
    issue: ValidationIssue
    requirement: RequirementView | None
    methodology_version: int | None


class ValidationService:
    """Callers must already have checked access to the project."""

    def __init__(self, session: Session, storage: OriginalStorage, settings: Settings):
        self._session = session
        self._runs = ValidationRepository(session)
        self._datasets = DatasetService(session, storage, settings)
        self._mappings = MappingService(session)
        self._preparation = PreparationService(session, storage, settings)
        self._methodology = MethodologyService(session)

    def run(
        self,
        project_id: uuid.UUID,
        dataset_id: uuid.UUID,
        *,
        trigger: RunTrigger,
        user_id: str,
    ) -> RunView:
        """Check a dataset with its current mapping and active methodology.

        Synchronous for now. If the checks cannot finish, the run is returned as
        ``failed`` and has no findings.
        """
        dataset = self._datasets.get(project_id, dataset_id).dataset
        run = ValidationRun(
            project_id=project_id,
            dataset_id=dataset.id,
            trigger=trigger,
            status=RunStatus.RUNNING,
            rule_set_version=RULE_SET_VERSION,
            started_by=user_id,
        )
        with self._saving():
            self._runs.add(run)
        try:
            with self._saving():
                self._check(run)
        except Exception as error:  # a run must never be left unfinished
            logger.warning("Run failed id=%s error=%s", run.id, type(error).__name__)
            self._fail(run, error)
        logger.info(
            "Validation run id=%s dataset=%s status=%s errors=%d warnings=%d",
            run.id,
            dataset.id,
            run.status.value,
            run.error_count,
            run.warning_count,
        )
        return self._views([run])[0]

    def get_run(self, project_id: uuid.UUID, run_id: uuid.UUID) -> RunView:
        return self._views([self._require(project_id, run_id)])[0]

    def list_runs(
        self, project_id: uuid.UUID, dataset_id: uuid.UUID, *, limit: int, offset: int
    ) -> tuple[list[RunView], int]:
        self._datasets.get(project_id, dataset_id)
        runs, total = self._runs.list_runs(dataset_id, limit=limit, offset=offset)
        return self._views(runs), total

    def list_issues(
        self,
        project_id: uuid.UUID,
        run_id: uuid.UUID,
        *,
        limit: int | None = None,
        offset: int = 0,
    ) -> tuple[list[IssueView], int]:
        run = self._require(project_id, run_id)
        issues, total = self._runs.list_issues(run.id, limit=limit, offset=offset)
        return self._issue_views(run, issues), total

    def get_issue(
        self, project_id: uuid.UUID, run_id: uuid.UUID, issue_id: uuid.UUID
    ) -> IssueView:
        run = self._require(project_id, run_id)
        issue = self._runs.get_issue(run.id, issue_id)
        if issue is None:
            raise NotFoundError("issue_not_found", "Issue not found.")
        return self._issue_views(run, [issue])[0]

    # Helpers

    def _saving(self):
        return transaction(
            self._session, "edit_conflict", "Something changed meanwhile. Try again."
        )

    def _check(self, run: ValidationRun) -> None:
        dataset = self._datasets.get(run.project_id, run.dataset_id).dataset
        mapping = self._mappings.get(run.project_id, dataset.id)
        methodology = self._methodology.find_verified(
            run.project_id, dataset.experiment_id
        )
        if mapping.methodology_version != (
            methodology.version.version if methodology else None
        ):
            raise ConflictError(
                "methodology_changed",
                "The methodology changed during the run. Run the validation again.",
            )
        copy = self._preparation.build(run.project_id, dataset.id, mapping)
        requirements = methodology and [v.requirement for v in methodology.requirements]

        findings, results = run_general_checks(copy)
        more_findings, more_results = run_methodology_checks(
            copy, mapping, requirements
        )
        findings = sorted(
            [*findings, *more_findings],
            key=lambda finding: _MOST_SEVERE_FIRST.index(finding.severity),
        )
        self._runs.add(
            *(
                _to_issue(run, position, finding)
                for position, finding in enumerate(findings, start=1)
            )
        )
        severities = [finding.severity for finding in findings]
        run.error_count = severities.count(Severity.ERROR)
        run.warning_count = severities.count(Severity.WARNING)
        run.information_count = severities.count(Severity.INFORMATION)
        run.methodology_version_id = methodology.version.id if methodology else None
        run.column_mapping = _snapshot(mapping)
        run.checks = [_to_dict(result) for result in [*results, *more_results]]
        run.status = RunStatus.COMPLETED
        run.finished_at = utc_now()

    def _fail(self, run: ValidationRun, error: Exception) -> None:
        # The rollback has already undone everything else.
        with self._saving():
            run.status = RunStatus.FAILED
            is_known = isinstance(error, BrainError)
            run.error_code = error.code if is_known else "validation_failed"
            run.error_message = (
                error.message[:255]
                if is_known
                else "The checks could not be completed."
            )
            run.finished_at = utc_now()

    def _require(self, project_id: uuid.UUID, run_id: uuid.UUID) -> ValidationRun:
        run = self._runs.get_run(project_id, run_id)
        if run is None:
            raise NotFoundError("validation_run_not_found", "Validation run not found.")
        return run

    def _views(self, runs: Sequence[ValidationRun]) -> list[RunView]:
        numbers = self._runs.methodology_numbers(runs)
        return [RunView(run, numbers.get(run.methodology_version_id)) for run in runs]

    def _issue_views(
        self, run: ValidationRun, issues: Sequence[ValidationIssue]
    ) -> list[IssueView]:
        requirements = self._methodology.requirement_views(
            {issue.requirement_id for issue in issues} - {None}
        )
        number = self._views([run])[0].methodology_version
        return [
            IssueView(issue, requirements.get(issue.requirement_id), number)
            for issue in issues
        ]


def _to_issue(run: ValidationRun, position: int, finding: Finding) -> ValidationIssue:
    column = finding.column
    return ValidationIssue(
        run_id=run.id,
        position=position,
        issue_type=finding.issue_type,
        severity=finding.severity,
        source_engine=finding.engine,
        check_name=finding.check,
        description=finding.description,
        detection_method=finding.detection_method,
        rule=finding.rule,
        column_position=column.position if column else None,
        column_name=column.name if column else None,
        row_count=len(finding.rows),
        rows=finding.rows,
        examples=finding.examples,
        evidence=finding.evidence,
        requirement_id=finding.requirement_id,
    )


def _to_dict(result: CheckResult) -> dict:
    return {
        "source_engine": result.engine.value,
        "check": result.check,
        "ran": result.not_run_reason is None,
        "reason": result.not_run_reason,
    }


def _snapshot(mapping: MappingView) -> list[dict]:
    """The confirmed columns as this run used them; mappings can change later."""
    return [
        {
            "position": column.profile.position,
            "name": column.profile.name,
            "role": column.mapping.role.value,
            "variable": column.mapping.variable_name,
            "unit": column.mapping.unit,
        }
        for column in mapping.columns
        if column.mapping and not column.needs_confirmation
    ]
