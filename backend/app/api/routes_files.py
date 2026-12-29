"""File upload, listing and document text endpoints."""

import uuid
from typing import Annotated, Literal

from fastapi import APIRouter, File, Form, HTTPException, Query, Response, UploadFile

from app.api.dependencies import CurrentUserId, IngestionDep, ProjectAccess, SettingsDep
from app.api.schemas import (
    ErrorInfo,
    FileList,
    FileRecord,
    PassageList,
    PassageRecord,
    RejectedFile,
    UploadResponse,
)
from app.database.models import SourceType
from app.ingestion.errors import IngestionError
from app.integrations.local import from_browser_upload
from app.usage import LimitError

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
        except (IngestionError, LimitError) as error:
            is_fault = isinstance(error, IngestionError) and error.server_fault
            server_fault = server_fault or is_fault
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


@router.get("/files/{file_id}/passages", response_model=PassageList)
def list_passages(
    project_id: ProjectAccess,
    file_id: uuid.UUID,
    ingestion: IngestionDep,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
    offset: Annotated[int, Query(ge=0, le=1_000_000)] = 0,
):
    """The text extracted from a PDF, Word or text file, in document order.

    Extraction can make mistakes: always offer the original beside it.
    """
    record, passages, total = ingestion.passages(
        project_id, file_id, limit=limit, offset=offset
    )
    summary = record.parse_summary or {}
    return PassageList(
        file_id=record.id,
        file_version=record.version,
        processing_status=record.processing_status,
        processing_error=record.processing_error,
        processing_error_code=record.processing_error_code,
        extraction_version=summary.get("extraction_version"),
        issues=summary.get("issues", []),
        passages=[PassageRecord.model_validate(passage) for passage in passages],
        total=total,
    )
