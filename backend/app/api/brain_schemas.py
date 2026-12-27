"""Request and response shapes for Project Brain."""

import uuid
from typing import Annotated, Any, Literal, Self

from pydantic import BaseModel, ConfigDict, Field

from app.api.schemas import UtcDatetime
from app.database.models import (
    MethodologyStatus,
    RequirementKind,
    ProjectFile,
    RequirementOrigin,
    ResearchKind,
    ReviewStatus,
)
from app.project_brain.methodology import (
    MethodologyView,
    RequirementView,
    SuggestionResult,
)
from app.project_brain.overview import BrainOverview
from app.project_brain.requirements import Label
from app.project_brain.research import ResearchView

PageNumber = Annotated[int, Field(ge=1, le=1_000_000)]


class _Request(BaseModel):
    model_config = ConfigDict(extra="forbid")


class _Record(BaseModel):
    model_config = ConfigDict(from_attributes=True)


class ExperimentCreate(_Request):
    name: Label


class ExperimentRecord(_Record):
    id: uuid.UUID
    project_id: uuid.UUID
    name: str
    created_by: str
    created_at: UtcDatetime


class ExperimentList(BaseModel):
    experiments: list[ExperimentRecord]


class RequirementCreate(_Request):
    kind: RequirementKind
    value: dict[str, Any]  # checked against the kind by the service
    origin: RequirementOrigin = RequirementOrigin.MANUAL
    source_file_id: uuid.UUID | None = None
    source_page: PageNumber | None = None
    source_section: Label | None = None


class RequirementUpdate(_Request):
    """Send only the fields to change. A requirement's kind is fixed."""

    value: dict[str, Any] | None = None
    source_file_id: uuid.UUID | None = None
    source_page: PageNumber | None = None
    source_section: Label | None = None


class ReviewRequest(_Request):
    decision: Literal["verified", "rejected"]


class SourceFile(BaseModel):
    """A reference to one exact file version."""

    id: uuid.UUID
    original_filename: str
    version: int
    newer_version_available: bool

    @classmethod
    def from_file(
        cls, file: ProjectFile | None, latest_version: int | None
    ) -> "SourceFile | None":
        if file is None:
            return None
        return cls(
            id=file.id,
            original_filename=file.original_filename,
            version=file.version,
            newer_version_available=latest_version > file.version,
        )


class RequirementRecord(_Record):
    id: uuid.UUID
    kind: RequirementKind
    value: dict[str, Any]
    origin: RequirementOrigin
    source_file: SourceFile | None = None
    source_page: int | None
    source_section: str | None
    source_quote: str | None  # the sentence a suggestion was found in
    review_status: ReviewStatus
    reviewed_by: str | None
    reviewed_at: UtcDatetime | None
    created_by: str
    created_at: UtcDatetime

    @classmethod
    def from_view(cls, view: RequirementView) -> "RequirementRecord":
        record = cls.model_validate(view.requirement)
        record.source_file = SourceFile.from_file(
            view.source_file, view.latest_source_version
        )
        return record


class SuggestionRequest(_Request):
    source_file_id: uuid.UUID


class SuggestionResponse(BaseModel):
    added: list[RequirementRecord]
    already_present: int
    # Not searched, because they describe other studies or outcomes.
    skipped_sections: list[str]

    @classmethod
    def from_result(cls, result: SuggestionResult) -> "SuggestionResponse":
        return cls(
            added=[RequirementRecord.from_view(view) for view in result.added],
            already_present=result.already_present,
            skipped_sections=result.skipped_sections,
        )


class MethodologyVersionRecord(_Record):
    id: uuid.UUID
    experiment_id: uuid.UUID
    version: int
    status: MethodologyStatus
    created_by: str
    created_at: UtcDatetime
    activated_by: str | None
    activated_at: UtcDatetime | None


class MethodologyVersionList(BaseModel):
    versions: list[MethodologyVersionRecord]


class MethodologyDetail(MethodologyVersionRecord):
    requirements: list[RequirementRecord] = []

    @classmethod
    def from_view(cls, view: MethodologyView) -> "MethodologyDetail":
        detail = cls.model_validate(view.version)
        detail.requirements = [
            RequirementRecord.from_view(item) for item in view.requirements
        ]
        return detail


class ResearchCreate(_Request):
    """Provide either ``content`` or ``file_id``, never both."""

    kind: ResearchKind
    title: Label
    content: str | None = None
    file_id: uuid.UUID | None = None
    experiment_id: uuid.UUID | None = None


class ResearchUpdate(_Request):
    """Send only the fields to change.

    To swap text for a file, send ``content: null`` with the new ``file_id`` (and
    the reverse), so that written text is never discarded by accident.
    """

    # Optional to send, but may not be null.
    kind: ResearchKind = Field(default=None)
    title: Label = Field(default=None)
    content: str | None = None
    file_id: uuid.UUID | None = None
    experiment_id: uuid.UUID | None = None


class ResearchSummary(_Record):
    id: uuid.UUID
    project_id: uuid.UUID
    experiment_id: uuid.UUID | None
    kind: ResearchKind
    title: str
    content_preview: str | None = None  # the start of the text, for text items
    file: SourceFile | None = None
    created_by: str
    created_at: UtcDatetime
    updated_at: UtcDatetime

    @classmethod
    def from_view(cls, view: ResearchView) -> Self:
        record = cls.model_validate(view.item)
        record.content_preview = view.preview
        record.file = SourceFile.from_file(view.file, view.latest_file_version)
        return record


class ResearchRecord(ResearchSummary):
    content: str | None


class ResearchList(BaseModel):
    items: list[ResearchSummary]
    total: int


class ProjectSummary(_Record):
    id: uuid.UUID
    name: str
    created_at: UtcDatetime


class ProjectCreate(_Request):
    name: Label


class ProjectList(BaseModel):
    projects: list[ProjectSummary]
    total: int


class ExperimentOverview(ExperimentRecord):
    # The active version with verified requirements only; null if none is active.
    active_methodology: MethodologyDetail | None = None


class BrainRecord(BaseModel):
    project: ProjectSummary
    experiments: list[ExperimentOverview]
    research: ResearchList  # newest items; compare with ``total`` for more

    @classmethod
    def from_overview(cls, overview: BrainOverview) -> "BrainRecord":
        experiments = []
        for experiment in overview.experiments:
            record = ExperimentOverview.model_validate(experiment)
            if view := overview.methodologies.get(experiment.id):
                record.active_methodology = MethodologyDetail.from_view(view)
            experiments.append(record)
        return cls(
            project=ProjectSummary.model_validate(overview.project),
            experiments=experiments,
            research=ResearchList(
                items=[ResearchSummary.from_view(v) for v in overview.research],
                total=overview.research_total,
            ),
        )
