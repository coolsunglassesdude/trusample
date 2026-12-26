"""API response shapes. Storage locations are deliberately never included."""

import uuid
from datetime import datetime, timezone
from typing import Annotated

from pydantic import AfterValidator, BaseModel, ConfigDict

from app.database.models import ProcessingStatus, SourceType


def _as_utc(value: datetime) -> datetime:
    # SQLite drops the timezone; values are always stored in UTC.
    return value if value.tzinfo else value.replace(tzinfo=timezone.utc)


UtcDatetime = Annotated[datetime, AfterValidator(_as_utc)]


class FileRecord(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    project_id: uuid.UUID
    original_filename: str
    source_type: SourceType
    source_path: str | None
    file_type: str
    size_bytes: int
    sha256: str
    version: int
    processing_status: ProcessingStatus
    processing_error: str | None
    parse_summary: dict | None
    uploaded_by: str
    uploaded_at: UtcDatetime


class FileList(BaseModel):
    files: list[FileRecord]
    total: int


class ErrorInfo(BaseModel):
    code: str
    message: str


class RejectedFile(BaseModel):
    index: int  # position in the request, since filenames may repeat
    filename: str
    error: ErrorInfo


class UploadResponse(BaseModel):
    accepted: list[FileRecord]
    rejected: list[RejectedFile]
