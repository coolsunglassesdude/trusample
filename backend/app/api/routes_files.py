"""File upload and listing endpoints."""

from typing import Annotated, Literal

from fastapi import APIRouter, File, Form, HTTPException, Query, Response, UploadFile

from app.api.dependencies import CurrentUserId, IngestionDep, ProjectAccess, SettingsDep
from app.api.schemas import (
    ErrorInfo,
    FileList,
    FileRecord,
    RejectedFile,
    UploadResponse,
)
from app.database.models import SourceType
from app.ingestion.errors import IngestionError
from app.integrations.local import from_browser_upload

router = APIRouter(prefix="/api/projects/{project_id}", tags=["files"])


@router.post(
    "/files",
    status_code=201,
    response_model=UploadResponse,
    responses={
        207: {"model": UploadResponse, "description": "Some files were rejected"},
        422: {"description": "Every file was rejected, or the request was invalid"},
        500: {"description": "No file was accepted because of a server fault"},
    },
)
def upload_files(
    project_id: ProjectAccess,
    user_id: CurrentUserId,
    settings: SettingsDep,
    ingestion: IngestionDep,
    response: Response,
    files: Annotated[list[UploadFile], File()],
    # Browsers may not claim a cloud source; only the server sets those.
    source_type: Annotated[
        Literal["local_upload", "local_folder"], Form()
    ] = "local_upload",
):
    """Upload one or more files. Each file is accepted or rejected on its own."""
    if len(files) > settings.max_files_per_request:
        raise HTTPException(
            413,
            {
                "code": "too_many_files",
                "message": f"Upload at most {settings.max_files_per_request} files.",
            },
        )

    accepted: list[FileRecord] = []
    rejected: list[RejectedFile] = []
    server_fault = False
    for index, upload in enumerate(files):
        incoming = from_browser_upload(upload, SourceType(source_type))
        try:
            record = ingestion.ingest(
                incoming, project_id=project_id, uploaded_by=user_id
            )
            accepted.append(FileRecord.model_validate(record))
        except IngestionError as error:
            server_fault = server_fault or error.server_fault
            rejected.append(
                RejectedFile(
                    index=index,
                    filename=incoming.filename,
                    error=ErrorInfo(code=error.code, message=error.message),
                )
            )

    if rejected:
        response.status_code = 207 if accepted else (500 if server_fault else 422)
    return UploadResponse(accepted=accepted, rejected=rejected)


@router.get("/files", response_model=FileList)
def list_files(
    project_id: ProjectAccess,
    ingestion: IngestionDep,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
    offset: Annotated[int, Query(ge=0, le=1_000_000)] = 0,
):
    """List every version of every file in the project, newest first."""
    records, total = ingestion.list_files(project_id, limit=limit, offset=offset)
    return FileList(
        files=[FileRecord.model_validate(record) for record in records], total=total
    )
