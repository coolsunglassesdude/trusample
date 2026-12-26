"""Dataset registration, inspection and preview endpoints."""

import uuid
from typing import Annotated

from fastapi import APIRouter, Query

from app.api.dataset_schemas import (
    DatasetCreate,
    DatasetList,
    DatasetPreview,
    DatasetRecord,
    DatasetSummary,
)
from app.api.dependencies import CurrentUserId, DatasetDep, ProjectAccess

router = APIRouter(prefix="/api/projects/{project_id}/datasets", tags=["datasets"])


@router.post("", status_code=201, response_model=DatasetRecord)
def register_dataset(
    project_id: ProjectAccess,
    user_id: CurrentUserId,
    datasets: DatasetDep,
    body: DatasetCreate,
):
    """Register an uploaded CSV or Excel file and inspect its structure."""
    return DatasetRecord.from_view(
        datasets.register(project_id, **body.model_dump(), user_id=user_id)
    )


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
