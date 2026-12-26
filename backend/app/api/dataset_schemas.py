"""Request and response shapes for datasets."""

import uuid
from typing import Annotated, Self

from pydantic import BaseModel, ConfigDict, Field

from app.api.brain_schemas import SourceFile
from app.api.schemas import UtcDatetime
from app.database.models import ColumnRole
from app.dataset.inspection import MAX_COLUMNS, Inspection
from app.dataset.mapping import Decision, MappingView
from app.dataset.matching import Basis
from app.dataset.service import DatasetView, Preview
from app.project_brain.requirements import Label


class DatasetCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    experiment_id: uuid.UUID
    file_id: uuid.UUID
    # Needed only when a workbook has several sheets.
    sheet_name: Annotated[str, Field(min_length=1, max_length=255)] | None = None
    header_row: int = Field(default=1, ge=1, le=1000)
    replaces_dataset_id: uuid.UUID | None = None


class DatasetSummary(BaseModel):
    id: uuid.UUID
    project_id: uuid.UUID
    experiment_id: uuid.UUID
    file: SourceFile
    sheet_name: str | None
    header_row: int
    replaces_dataset_id: uuid.UUID | None
    row_count: int
    column_count: int
    finding_count: int
    created_by: str
    created_at: UtcDatetime

    @classmethod
    def from_view(cls, view: DatasetView) -> Self:
        dataset = view.dataset
        inspection = Inspection.model_validate(dataset.inspection)
        extra = {"inspection": inspection} if "inspection" in cls.model_fields else {}
        return cls(
            id=dataset.id,
            project_id=dataset.project_id,
            experiment_id=dataset.experiment_id,
            file=SourceFile.from_file(view.file, view.latest_file_version),
            sheet_name=dataset.sheet_name,
            header_row=dataset.header_row,
            replaces_dataset_id=dataset.replaces_dataset_id,
            row_count=inspection.row_count,
            column_count=len(inspection.columns),
            finding_count=len(inspection.findings),
            created_by=dataset.created_by,
            created_at=dataset.created_at,
            **extra,
        )


class DatasetRecord(DatasetSummary):
    inspection: Inspection


class DatasetList(BaseModel):
    datasets: list[DatasetSummary]
    total: int


class PreviewRow(BaseModel):
    row_number: int  # as in the original file
    values: list[str | int | float | bool | None]


class DatasetPreview(BaseModel):
    columns: list[str | None]
    rows: list[PreviewRow]
    has_shortened_text: bool

    @classmethod
    def from_preview(cls, preview: Preview) -> Self:
        return cls(
            columns=preview.columns,
            rows=[PreviewRow(row_number=n, values=v) for n, v in preview.rows],
            has_shortened_text=preview.has_shortened_text,
        )


class ColumnDecision(BaseModel):
    model_config = ConfigDict(extra="forbid")

    position: int = Field(ge=1, le=MAX_COLUMNS)
    role: ColumnRole
    variable: Label | None = None
    unit: Label | None = None

    def to_decision(self) -> Decision:
        return Decision(self.position, self.role, self.variable, self.unit)


class MappingUpdate(BaseModel):
    """All confirmed columns. Columns left out become undecided again."""

    model_config = ConfigDict(extra="forbid")

    # From GET, so that a change of methodology in between is noticed.
    methodology_version: int = Field(ge=1)
    columns: list[ColumnDecision] = Field(max_length=MAX_COLUMNS)


class _Response(BaseModel):
    model_config = ConfigDict(from_attributes=True)


class VariableRecord(_Response):
    name: str
    unit: str | None
    required: bool


class ConfirmedColumn(BaseModel):
    role: ColumnRole
    variable: str | None
    unit: str | None
    methodology_version: int
    confirmed_by: str
    confirmed_at: UtcDatetime
    # True if the methodology has changed so that this no longer fits.
    needs_confirmation: bool


class SuggestionRecord(_Response):
    role: ColumnRole
    variable: str | None
    unit: str | None
    basis: Basis
    uncertain: bool


class ColumnRecord(BaseModel):
    position: int
    name: str | None
    confirmed: ConfirmedColumn | None
    suggestion: SuggestionRecord | None  # only for undecided columns


class IssueRecord(_Response):
    code: str
    message: str
    column_position: int | None
    variable: str | None


class MappingRecord(BaseModel):
    dataset_id: uuid.UUID
    methodology_version: int | None
    variables: list[VariableRecord]
    columns: list[ColumnRecord]
    issues: list[IssueRecord]

    @classmethod
    def from_view(cls, view: MappingView) -> Self:
        columns = []
        for column in view.columns:
            confirmed = None
            if mapping := column.mapping:
                confirmed = ConfirmedColumn(
                    role=mapping.role,
                    variable=mapping.variable_name,
                    unit=mapping.unit,
                    methodology_version=mapping.methodology_version,
                    confirmed_by=mapping.confirmed_by,
                    confirmed_at=mapping.confirmed_at,
                    needs_confirmation=column.needs_confirmation,
                )
            columns.append(
                ColumnRecord(
                    position=column.profile.position,
                    name=column.profile.name,
                    confirmed=confirmed,
                    suggestion=(
                        SuggestionRecord.model_validate(column.suggestion)
                        if column.suggestion
                        else None
                    ),
                )
            )
        return cls(
            dataset_id=view.dataset_id,
            methodology_version=view.methodology_version,
            variables=[VariableRecord.model_validate(v) for v in view.variables],
            columns=columns,
            issues=[IssueRecord.model_validate(issue) for issue in view.issues],
        )
