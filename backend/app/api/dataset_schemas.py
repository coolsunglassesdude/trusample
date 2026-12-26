"""Request and response shapes for datasets."""

import uuid
from typing import Annotated, Self

from pydantic import BaseModel, ConfigDict, Field

from app.api.brain_schemas import SourceFile
from app.api.schemas import UtcDatetime
from app.dataset.inspection import Inspection
from app.dataset.service import DatasetView, Preview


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
