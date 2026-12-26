"""Request and response shapes for experiments and methodology."""

import uuid
from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from app.api.schemas import UtcDatetime
from app.database.models import (
    MethodologyStatus,
    RequirementKind,
    RequirementOrigin,
    ReviewStatus,
)
from app.project_brain.methodology import MethodologyView, RequirementView
from app.project_brain.requirements import Label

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
    """The exact file version a requirement came from."""

    id: uuid.UUID
    original_filename: str
    version: int
    newer_version_available: bool


class RequirementRecord(_Record):
    id: uuid.UUID
    kind: RequirementKind
    value: dict[str, Any]
    origin: RequirementOrigin
    source_file: SourceFile | None = None
    source_page: int | None
    source_section: str | None
    review_status: ReviewStatus
    reviewed_by: str | None
    reviewed_at: UtcDatetime | None
    created_by: str
    created_at: UtcDatetime

    @classmethod
    def from_view(cls, view: RequirementView) -> "RequirementRecord":
        record = cls.model_validate(view.requirement)
        if view.source_file:
            record.source_file = SourceFile(
                id=view.source_file.id,
                original_filename=view.source_file.original_filename,
                version=view.source_file.version,
                newer_version_available=(
                    view.latest_source_version > view.source_file.version
                ),
            )
        return record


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
