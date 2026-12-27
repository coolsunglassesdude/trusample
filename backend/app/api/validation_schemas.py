"""Response shapes for validation runs and their issues."""

import uuid
from typing import Any, Self

from pydantic import BaseModel, ConfigDict

from app.api.brain_schemas import RequirementRecord
from app.api.schemas import ErrorInfo, UtcDatetime
from app.database.models import (
    ColumnRole,
    RunStatus,
    RunTrigger,
    Severity,
    SourceEngine,
)
from app.dataset.display import Displayed
from app.validation.service import IssueView, RunView

_ROWS_IN_LIST = 100


class CheckRecord(BaseModel):
    source_engine: SourceEngine
    check: str
    ran: bool
    reason: str | None  # why it did not run


class MappedColumn(BaseModel):
    position: int
    name: str | None
    role: ColumnRole
    variable: str | None
    unit: str | None


class IssueTotals(BaseModel):
    error: int
    warning: int
    information: int


class RunRecord(BaseModel):
    id: uuid.UUID
    project_id: uuid.UUID
    dataset_id: uuid.UUID
    trigger: RunTrigger
    status: RunStatus
    error: ErrorInfo | None  # why the run failed
    rule_set_version: int
    methodology_version: int | None
    totals: IssueTotals
    checks: list[CheckRecord]
    column_mapping: list[MappedColumn]
    started_by: str
    created_at: UtcDatetime
    finished_at: UtcDatetime | None

    @classmethod
    def from_view(cls, view: RunView) -> Self:
        run = view.run
        return cls(
            id=run.id,
            project_id=run.project_id,
            dataset_id=run.dataset_id,
            trigger=run.trigger,
            status=run.status,
            error=(
                ErrorInfo(code=run.error_code, message=run.error_message)
                if run.error_code
                else None
            ),
            rule_set_version=run.rule_set_version,
            methodology_version=view.methodology_version,
            totals=IssueTotals(
                error=run.error_count,
                warning=run.warning_count,
                information=run.information_count,
            ),
            checks=run.checks or [],
            column_mapping=run.column_mapping or [],
            started_by=run.started_by,
            created_at=run.created_at,
            finished_at=run.finished_at,
        )


class RunList(BaseModel):
    runs: list[RunRecord]
    total: int


class Example(BaseModel):
    row: int
    value: Displayed


class IssueRecord(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    run_id: uuid.UUID
    position: int
    issue_type: str
    severity: Severity
    source_engine: SourceEngine
    check_name: str
    description: str
    detection_method: str
    rule: str
    column_position: int | None
    column_name: str | None
    row_count: int
    rows: list[int]  # numbered as in the original; the first 100 in a list
    examples: list[Example]
    evidence: dict[str, Any]
    methodology_version: int | None = None  # for methodology issues
    requirement: RequirementRecord | None = None

    @classmethod
    def from_view(cls, view: IssueView, *, all_rows: bool = False) -> Self:
        # ``requirement`` is not on the database object, so it is filled in here.
        record = cls.model_validate(view.issue)
        if not all_rows:
            record.rows = record.rows[:_ROWS_IN_LIST]
        if view.issue.source_engine is SourceEngine.METHODOLOGY:
            record.methodology_version = view.methodology_version
        if view.requirement:
            record.requirement = RequirementRecord.from_view(view.requirement)
        return record


class IssueList(BaseModel):
    issues: list[IssueRecord]
    total: int
