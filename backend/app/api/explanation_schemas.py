"""Response shapes for explanations."""

import uuid
from collections import Counter
from typing import Literal, Self

from pydantic import BaseModel

from app.api.issue_schemas import ConsolidatedIssueRecord
from app.api.schemas import ErrorInfo, UtcDatetime
from app.database.models import ExplanationStatus
from app.explanation.service import ExplainedIssue, ExplanationView

NOT_REQUESTED = "not_requested"


class ExplanationSource(BaseModel):
    """A supplied requirement or research excerpt that Claude says it used."""

    kind: Literal["requirement", "research"]
    requirement_id: uuid.UUID | None
    research_item_id: uuid.UUID | None
    title: str | None
    file_id: uuid.UUID | None
    file_name: str | None
    file_version: int | None
    page: int | None
    section: str | None


class ExplanationRecord(BaseModel):
    """Written by Claude. The researcher decides what to do."""

    explanation: str
    implications: str
    possible_causes: list[str]  # possibilities, not facts
    recommendations: list[str]
    uncertainty: str | None
    sources: list[ExplanationSource]
    model: str
    prompt_version: int
    requested_by: str
    created_at: UtcDatetime


class ExplainedIssueRecord(BaseModel):
    issue: ConsolidatedIssueRecord  # exactly as in the report, never from Claude
    status: ExplanationStatus | Literal["not_requested"]
    error: ErrorInfo | None  # why it failed
    explanation: ExplanationRecord | None

    @classmethod
    def from_item(cls, item: ExplainedIssue, dataset_id: uuid.UUID) -> Self:
        record = item.explanation
        explanation = error = None
        if record and record.status is ExplanationStatus.COMPLETED:
            explanation = ExplanationRecord(
                **record.content,
                sources=record.sources,
                model=record.model,
                prompt_version=record.prompt_version,
                requested_by=record.requested_by,
                created_at=record.created_at,
            )
        if record and record.error_code:
            error = ErrorInfo(code=record.error_code, message=record.error_message)
        return cls(
            issue=ConsolidatedIssueRecord.from_issue(item.issue, dataset_id),
            status=record.status if record else NOT_REQUESTED,
            error=error,
            explanation=explanation,
        )


class ExplanationTotals(BaseModel):
    completed: int
    failed: int
    pending: int
    not_requested: int


class ExplanationList(BaseModel):
    run_id: uuid.UUID
    totals: ExplanationTotals  # of all issues, on all pages
    total: int
    issues: list[ExplainedIssueRecord]

    @classmethod
    def from_view(cls, view: ExplanationView, *, limit: int, offset: int) -> Self:
        counts = Counter(
            item.explanation.status.value if item.explanation else NOT_REQUESTED
            for item in view.issues
        )
        dataset_id = view.report.dataset.dataset.id
        return cls(
            run_id=view.report.run.run.id,
            totals=ExplanationTotals(
                **{name: counts[name] for name in ExplanationTotals.model_fields}
            ),
            total=len(view.issues),
            issues=[
                ExplainedIssueRecord.from_item(item, dataset_id)
                for item in view.issues[offset : offset + limit]
            ],
        )
