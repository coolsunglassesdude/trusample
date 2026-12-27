"""Bodies for validation runs and findings.

As in the frontend's ``src/types/validation.ts`` and ``src/types/finding.ts``.
"""

import uuid
from typing import Literal

from pydantic import Field

from app.api.v1.dataset_schemas import (
    ColumnMapping,
    DatasetVersionSummary,
    MethodologySelection,
)
from app.api.v1.project_schemas import (
    DatasetVersionRef,
    FindingCounts,
    MethodologyRef,
    RunSummary,
)
from app.api.v1.schemas import Schema, Timestamp
from app.checks.service import (
    CHECKS,
    FindingView,
    ResultsView,
    RunView,
    SetupView,
    is_general,
)
from app.database.models import (
    FindingReviewStatus,
    RequirementType,
    RunStatus,
    Severity,
    ValidationType,
    run_code,
)
from app.dataset.versions import DataRow

Check = Literal[CHECKS]
Engine = Literal["general", "methodology"]


def _engine(check: str) -> Engine:
    return "general" if is_general(check) else "methodology"


class RunInput(MethodologySelection):
    dataset_id: uuid.UUID
    version: int = Field(ge=1, le=2**31 - 1)
    type: ValidationType
    checks: list[Check]


class ReviewInput(Schema):
    status: FindingReviewStatus


class BlockedReasons(Schema):
    general: str | None
    methodology: str | None


class ValidationSetup(Schema):
    dataset: DatasetVersionSummary
    methodologies: list[MethodologyRef]
    methodology: MethodologyRef | None
    unverified_methodology: MethodologyRef | None
    mappings: list[ColumnMapping]
    covered_requirements: list[RequirementType]
    blocked: BlockedReasons

    @classmethod
    def from_view(cls, view: SetupView) -> "ValidationSetup":
        return cls(
            dataset=DatasetVersionSummary.from_view(view.version),
            methodologies=view.choice.methodologies,
            methodology=view.choice.methodology,
            unverified_methodology=view.choice.unverified,
            mappings=view.choice.links,
            covered_requirements=view.covered,
            blocked=BlockedReasons(
                general=view.general_blocked, methodology=view.methodology_blocked
            ),
        )


class ValidationRunSummary(RunSummary):
    @staticmethod
    def fields_of(view: RunView) -> dict:
        run = view.run
        return {
            "id": run_code(run.number),
            "project_id": run.project_id,
            "project_name": view.project_name,
            "experiment_id": view.dataset.experiment_id,
            "dataset": DatasetVersionRef(
                dataset_id=view.dataset.id, name=view.dataset.name, version=view.version
            ),
            "methodology": view.methodology,
            "status": run.status,
            "started_at": run.started_at,
            "finding_counts": FindingCounts(
                error=run.error_count,
                warning=run.warning_count,
                information=run.information_count,
                needs_review=run.needs_review_count,
            )
            if run.status is RunStatus.COMPLETED
            else None,
        }

    @classmethod
    def from_view(cls, view: RunView) -> "ValidationRunSummary":
        return cls(**cls.fields_of(view))


class CheckResult(Schema):
    check: Check
    engine: Engine
    status: Literal["waiting", "running", "completed", "not_completed"]
    finding_counts: FindingCounts | None


class ConfirmedColumn(Schema):
    column: str
    variable: str


class ValidationRunDetails(ValidationRunSummary):
    type: ValidationType
    completed_at: Timestamp | None
    failure_reason: str | None
    checks: list[CheckResult]
    mappings: list[ConfirmedColumn]

    @staticmethod
    def fields_of(view: RunView) -> dict:
        run = view.run
        return {
            **ValidationRunSummary.fields_of(view),
            "type": run.type,
            "completed_at": run.completed_at,
            "failure_reason": run.failure_reason,
            "checks": [
                CheckResult(
                    check=item["check"],
                    engine=_engine(item["check"]),
                    status=item["status"],
                    finding_counts=item["counts"],
                )
                for item in run.checks
            ],
            "mappings": run.mappings,
        }


class EvidenceItem(Schema):
    label: str
    value: str


class RequirementRef(Schema):
    statement: str
    source: str | None
    methodology: MethodologyRef


class Finding(Schema):
    id: str
    run_id: str
    check: Check
    engine: Engine
    severity: Severity
    title: str
    description: str
    column: str | None
    # Numbered as in the uploaded file, where the first row below the header is usually 2.
    rows: list[int]
    evidence: list[EvidenceItem]
    rule: str
    requirement: RequirementRef | None
    review_status: FindingReviewStatus

    @classmethod
    def from_view(cls, view: FindingView, run: RunView) -> "Finding":
        finding, requirement = view.finding, view.requirement
        return cls(
            id=view.id,
            run_id=run_code(run.run.number),
            check=finding.check_name,
            engine=_engine(finding.check_name),
            severity=finding.severity,
            title=finding.title,
            description=finding.description,
            column=finding.column_name,
            rows=finding.rows,
            evidence=finding.evidence,
            rule=finding.rule,
            requirement=requirement
            and RequirementRef(
                statement=requirement.statement,
                source=requirement.source,
                methodology=run.methodology,
            ),
            review_status=view.review,
        )


class RunResults(Schema):
    run: ValidationRunDetails
    experiment_name: str
    findings: list[Finding]

    @classmethod
    def from_view(cls, view: ResultsView) -> "RunResults":
        return cls(
            run=ValidationRunDetails.from_view(view.run),
            experiment_name=view.run.experiment_name,
            findings=[Finding.from_view(f, view.run) for f in view.findings],
        )


class AffectedRow(Schema):
    number: int
    values: DataRow


class AffectedRows(Schema):
    columns: list[str]
    rows: list[AffectedRow]
