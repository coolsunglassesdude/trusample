"""Bodies for explanations, as in the frontend's ``src/types/finding.ts``."""

import uuid
from typing import Literal

from app.api.v1.dataset_schemas import ResearchPassage
from app.api.v1.schemas import Schema, Timestamp, text_up_to
from app.api.v1.validation_schemas import RunResults
from app.database.models import (
    ExplanationStatus,
    FeedbackRating,
    FindingExplanation,
)
from app.explanation.findings import ExplainedFinding, RunExplanationsView


class ExplanationInput(Schema):
    finding_ids: list[str]


class FeedbackInput(Schema):
    rating: FeedbackRating
    note: text_up_to(1000)


class ExplanationFeedback(FeedbackInput):
    given_at: Timestamp


class Explanation(Schema):
    id: uuid.UUID
    finding_id: str
    version: int
    generated_at: Timestamp
    generated_by: str
    detected: str
    significance: str
    causes: list[str]
    investigations: list[str]
    limitations: list[str]
    passages: list[ResearchPassage]
    # Whether any passage of the Research Set relates to the finding.
    sufficient_evidence: bool
    feedback: ExplanationFeedback | None

    @classmethod
    def from_record(cls, record: FindingExplanation, finding_id: str) -> "Explanation":
        return cls(
            id=record.id,
            finding_id=finding_id,
            version=record.version,
            generated_at=record.generated_at,
            generated_by=record.model,
            **record.content,
            passages=record.passages,
            sufficient_evidence=bool(record.passages),
            feedback=record.feedback_rating
            and ExplanationFeedback(
                rating=record.feedback_rating,
                note=record.feedback_note,
                given_at=record.feedback_at,
            ),
        )


class FindingExplanations(Schema):
    finding_id: str
    status: Literal["not_generated", "generating", "completed", "failed"]
    failure_reason: str | None
    versions: list[Explanation]

    @classmethod
    def from_view(cls, view: ExplainedFinding) -> "FindingExplanations":
        request, finding_id = view.request, view.finding.id
        status = "not_generated"
        if request:
            is_pending = request.status is ExplanationStatus.PENDING
            status = "generating" if is_pending else request.status.value
        return cls(
            finding_id=finding_id,
            status=status,
            failure_reason=request and request.failure_reason,
            versions=[Explanation.from_record(v, finding_id) for v in view.versions],
        )


class RunExplanations(RunResults):
    explanations: list[FindingExplanations]

    @classmethod
    def from_view(cls, view: RunExplanationsView) -> "RunExplanations":
        return cls(
            **dict(RunResults.from_view(view.results)),
            explanations=[FindingExplanations.from_view(f) for f in view.findings],
        )


class RequestedExplanations(RunExplanations):
    # How many of the requested findings don't fit in what may be explained now.
    left_out: int
