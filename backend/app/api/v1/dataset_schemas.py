"""Bodies for datasets, as in the frontend's ``src/types/dataset.ts``."""

import uuid
from typing import Literal

from app.api.v1.project_schemas import DatasetVersionRef, MethodologyRef
from app.api.v1.schemas import Schema, Timestamp
from app.database.models import DatasetStatus, DocumentCategory
from app.dataset.overview import DatasetOverview
from app.dataset.profile import ColumnType
from app.dataset.research_set import PassageView
from app.dataset.versions import DataRow, VersionView


class DatasetVersionSummary(DatasetVersionRef):
    filename: str
    format: Literal["csv", "xlsx"]
    size_bytes: int
    uploaded_at: Timestamp
    status: DatasetStatus
    experiment_id: uuid.UUID
    experiment_name: str
    is_latest: bool

    @classmethod
    def from_view(cls, view: VersionView) -> "DatasetVersionSummary":
        return cls(
            dataset_id=view.dataset.id,
            name=view.dataset.name,
            version=view.version.version,
            filename=view.file.original_filename,
            format=view.file.file_type,
            size_bytes=view.file.size_bytes,
            uploaded_at=view.file.uploaded_at,
            status=view.version.status,
            experiment_id=view.dataset.experiment_id,
            experiment_name=view.experiment_name,
            is_latest=view.version.version == view.latest_version,
        )


class MethodologySelection(Schema):
    """None lets the backend choose, exactly as for the overview."""

    methodology_id: uuid.UUID | None


class MappingInput(MethodologySelection):
    column: str
    variable: str | None


class RowPage(Schema):
    items: list[DataRow]
    total: int


class ColumnProfile(Schema):
    name: str
    type: ColumnType
    missing: int
    unique: int
    unit: str | None


class DatasetInspection(Schema):
    row_count: int
    missing_values: int
    duplicate_rows: int
    columns: list[ColumnProfile]
    preview: list[DataRow]


class ColumnMapping(Schema):
    column: str
    variable: str | None
    status: Literal["confirmed", "suggested", "needs_review", "unmapped"]


class PreparationEntry(Schema):
    id: str
    kind: Literal["system", "researcher", "not_performed"]
    description: str
    occurred_at: Timestamp


class ResearchPassage(Schema):
    id: uuid.UUID
    document_id: uuid.UUID
    filename: str
    document_version: int
    category: DocumentCategory
    source: str
    text: str
    matched_terms: list[str]
    relevance: float

    @classmethod
    def from_view(cls, view: PassageView) -> "ResearchPassage":
        return cls(
            id=view.passage.id,
            document_id=view.document.id,
            filename=view.file.original_filename,
            document_version=view.file.version,
            category=view.document.category,
            source=view.passage.source,
            text=view.passage.text,
            matched_terms=view.passage.matched_terms,
            relevance=view.passage.relevance,
        )


class ResearchSet(Schema):
    prepared_at: Timestamp
    passages: list[ResearchPassage]


class ReadinessItem(Schema):
    step: Literal["inspection", "mappings", "preparation", "methodology", "research_set"]
    complete: bool
    detail: str


class DatasetOverviewRecord(Schema):
    dataset: DatasetVersionSummary
    project_id: uuid.UUID
    description: str
    versions: list[int]
    inspection: DatasetInspection | None
    inspection_error: str | None
    methodologies: list[MethodologyRef]
    methodology: MethodologyRef | None
    unverified_methodology: MethodologyRef | None
    variables: list[str]
    mappings: list[ColumnMapping]
    log: list[PreparationEntry]
    research_set: ResearchSet | None
    readiness: list[ReadinessItem]

    @classmethod
    def from_view(cls, view: DatasetOverview) -> "DatasetOverviewRecord":
        profile = view.profile
        choice, research_set = view.choice, view.research_set
        return cls(
            dataset=DatasetVersionSummary.from_view(view.version),
            project_id=view.version.dataset.project_id,
            description=view.version.dataset.description,
            versions=view.versions,
            inspection=profile
            and DatasetInspection(
                row_count=profile.row_count,
                missing_values=profile.missing_values,
                duplicate_rows=profile.duplicate_rows,
                columns=profile.columns,
                preview=view.preview,
            ),
            inspection_error=view.error,
            methodologies=choice.methodologies,
            methodology=choice.methodology,
            unverified_methodology=choice.unverified,
            variables=choice.variables,
            mappings=choice.links,
            log=view.log,
            research_set=research_set
            and ResearchSet(
                prepared_at=research_set.prepared_at,
                passages=[ResearchPassage.from_view(p) for p in research_set.passages],
            ),
            readiness=view.readiness,
        )
