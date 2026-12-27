"""Datasets and their versions: the frontend's ``DatasetService``."""

import uuid
from typing import Annotated

from fastapi import APIRouter, File, Form, Path, Query, UploadFile
from fastapi.responses import StreamingResponse

from app.api.dependencies import (
    CurrentUserId,
    DatasetOverviewDep,
    DatasetVersionDep,
    OwnProject,
)
from app.api.v1 import files
from app.api.v1.dataset_schemas import (
    DatasetOverviewRecord,
    DatasetVersionSummary,
    RowPage,
)
from app.api.v1.project_schemas import DatasetVersionRef
from app.api.v1.schemas import OneLine, text_up_to
from app.dataset.versions import NewDataset

router = APIRouter(prefix="/projects/{project_id}/datasets", tags=["v1 datasets"])

Version = Annotated[int, Path(ge=1, le=2**31 - 1)]


@router.get("")
def list_datasets(
    project_id: OwnProject, datasets: DatasetVersionDep
) -> list[DatasetVersionSummary]:
    """Every version of every dataset, the newest upload first."""
    return [DatasetVersionSummary.from_view(view) for view in datasets.list(project_id)]


@router.post("", status_code=201)
def register_dataset(
    project_id: OwnProject,
    user_id: CurrentUserId,
    datasets: DatasetVersionDep,
    file: Annotated[UploadFile, File()],
    # The service explains what is missing, in the frontend's words.
    name: Annotated[OneLine, Form()] = "",
    experiment_id: Annotated[uuid.UUID | None, Form(alias="experimentId")] = None,
    description: Annotated[text_up_to(300), Form()] = "",
) -> DatasetVersionRef:
    """Answers once the file is stored. Its status shows when it has been read."""
    with files.receive(file) as incoming:
        dataset, version = datasets.upload(
            project_id,
            incoming,
            NewDataset(name, experiment_id, description),
            user_id=user_id,
        )
    return DatasetVersionRef(dataset_id=dataset.id, name=dataset.name, version=version)


@router.post("/{dataset_id}/versions", status_code=201)
def register_version(
    project_id: OwnProject,
    dataset_id: uuid.UUID,
    user_id: CurrentUserId,
    datasets: DatasetVersionDep,
    file: Annotated[UploadFile, File()],
) -> DatasetVersionRef:
    """Add the next version. Earlier versions and their files stay as they are."""
    with files.receive(file) as incoming:
        dataset, version = datasets.upload(
            project_id, incoming, dataset_id, user_id=user_id
        )
    return DatasetVersionRef(dataset_id=dataset.id, name=dataset.name, version=version)


@router.get("/{dataset_id}/versions/{version}")
def get_dataset_overview(
    project_id: OwnProject,
    dataset_id: uuid.UUID,
    version: Version,
    overviews: DatasetOverviewDep,
    methodology_id: Annotated[str | None, Query(alias="methodologyId")] = None,
) -> DatasetOverviewRecord:
    # The frontend passes on whatever is in the page's address.
    try:
        chosen = uuid.UUID(methodology_id) if methodology_id else None
    except ValueError:
        chosen = None
    return DatasetOverviewRecord.from_view(
        overviews.get(project_id, dataset_id, version, methodology_id=chosen)
    )


@router.get("/{dataset_id}/versions/{version}/rows")
def list_rows(
    project_id: OwnProject,
    dataset_id: uuid.UUID,
    version: Version,
    datasets: DatasetVersionDep,
    page: Annotated[int, Query(ge=1, le=1_000_000)] = 1,
    page_size: Annotated[int, Query(alias="pageSize", ge=1, le=100)] = 20,
) -> RowPage:
    """The rows in file order, with every value as it is written."""
    rows, total = datasets.rows(
        project_id, dataset_id, version, page=page, page_size=page_size
    )
    return RowPage(items=rows, total=total)


@router.get("/{dataset_id}/versions/{version}/original")
def download_original(
    project_id: OwnProject,
    dataset_id: uuid.UUID,
    version: Version,
    datasets: DatasetVersionDep,
) -> StreamingResponse:
    return files.send(*datasets.open_original(project_id, dataset_id, version))
