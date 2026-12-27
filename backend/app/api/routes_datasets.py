"""Dataset registration, inspection, column mapping and preparation endpoints."""

import uuid
from typing import Annotated

from fastapi import APIRouter, Body, Query

from app.api.dataset_schemas import (
    DatasetCreate,
    DatasetList,
    DatasetPreview,
    DatasetRecord,
    DatasetSummary,
    MappingRecord,
    MappingUpdate,
    WorkingCopyRecord,
)
from app.api.dependencies import (
    CurrentUserId,
    DatasetDep,
    MappingDep,
    PreparationDep,
    ProjectAccess,
    ValidationDep,
)
from app.database.models import RunTrigger

router = APIRouter(prefix="/api/projects/{project_id}/datasets", tags=["datasets"])

_MAPPING_EXAMPLE = {
    "methodology_version": 1,
    "columns": [
        {"position": 1, "role": "sample_id"},
        {"position": 2, "role": "variable", "variable": "Plant height", "unit": "cm"},
        {"position": 3, "role": "ignored"},
    ],
}


@router.post("", status_code=201, response_model=DatasetRecord)
def register_dataset(
    project_id: ProjectAccess,
    user_id: CurrentUserId,
    datasets: DatasetDep,
    validation: ValidationDep,
    body: DatasetCreate,
):
    """Register an uploaded CSV or Excel file and inspect its structure.

    This also starts the dataset's first validation run.
    """
    view = datasets.register(project_id, **body.model_dump(), user_id=user_id)
    validation.run(
        project_id, view.dataset.id, trigger=RunTrigger.AUTOMATIC, user_id=user_id
    )
    return DatasetRecord.from_view(view)


@router.get("", response_model=DatasetList)
def list_datasets(
    project_id: ProjectAccess,
    datasets: DatasetDep,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
    offset: Annotated[int, Query(ge=0, le=1_000_000)] = 0,
):
    """List datasets, newest first."""
    views, total = datasets.list(project_id, limit=limit, offset=offset)
    return DatasetList(
        datasets=[DatasetSummary.from_view(view) for view in views], total=total
    )


@router.get("/{dataset_id}", response_model=DatasetRecord)
def get_dataset(project_id: ProjectAccess, dataset_id: uuid.UUID, datasets: DatasetDep):
    return DatasetRecord.from_view(datasets.get(project_id, dataset_id))


@router.get("/{dataset_id}/preview", response_model=DatasetPreview)
def preview_dataset(
    project_id: ProjectAccess,
    dataset_id: uuid.UUID,
    datasets: DatasetDep,
    rows: Annotated[int, Query(ge=1, le=100)] = 20,
):
    """The first rows that contain data, as written in the original file."""
    return DatasetPreview.from_preview(
        datasets.preview(project_id, dataset_id, limit=rows)
    )


@router.get("/{dataset_id}/mapping", response_model=MappingRecord)
def get_mapping(project_id: ProjectAccess, dataset_id: uuid.UUID, mapping: MappingDep):
    """Confirmed columns, suggestions for the rest, and what is still missing."""
    return MappingRecord.from_view(mapping.get(project_id, dataset_id))


@router.put("/{dataset_id}/mapping", response_model=MappingRecord)
def save_mapping(
    project_id: ProjectAccess,
    dataset_id: uuid.UUID,
    user_id: CurrentUserId,
    mapping: MappingDep,
    body: Annotated[MappingUpdate, Body(examples=[_MAPPING_EXAMPLE])],
):
    """Confirm what columns mean. This replaces all earlier decisions."""
    return MappingRecord.from_view(
        mapping.save(
            project_id,
            dataset_id,
            [column.to_decision() for column in body.columns],
            methodology_version=body.methodology_version,
            user_id=user_id,
        )
    )


@router.get("/{dataset_id}/working-copy", response_model=WorkingCopyRecord)
def get_working_copy(
    project_id: ProjectAccess,
    dataset_id: uuid.UUID,
    preparation: PreparationDep,
    rows: Annotated[int, Query(ge=1, le=100)] = 20,
):
    """How the data is read for validation: every change, and the first rows.

    Rebuilt from the original each time. Nothing is saved.
    """
    return WorkingCopyRecord.from_working_copy(
        preparation.build(project_id, dataset_id), rows=rows
    )
