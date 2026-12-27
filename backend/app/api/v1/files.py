"""Uploading and downloading files, the same way for documents and datasets."""

from collections.abc import Iterator
from contextlib import contextmanager
from typing import BinaryIO
from urllib.parse import quote

from fastapi import HTTPException, UploadFile
from fastapi.responses import StreamingResponse

from app.database.models import ProjectFile, SourceType
from app.ingestion.errors import IngestionError
from app.ingestion.incoming import IncomingFile
from app.integrations.local import from_browser_upload

_CHUNK = 1024 * 1024


@contextmanager
def receive(upload: UploadFile) -> Iterator[IncomingFile]:
    """Use the uploaded file inside the block. Refusals become v1 errors."""
    incoming = from_browser_upload(upload, SourceType.LOCAL_UPLOAD)
    # Browsers guess it from the computer's settings. The content is checked instead.
    incoming.content_type = None
    try:
        yield incoming
    except IngestionError as error:
        raise HTTPException(
            503 if error.server_fault else 422,
            {"code": error.code, "message": error.message},
        ) from error


def send(file: ProjectFile, stream: BinaryIO) -> StreamingResponse:
    """The original, unchanged and under its own name."""
    return send_as(file.original_filename, file.size_bytes, stream)


def send_as(filename: str, size_bytes: int, stream: BinaryIO) -> StreamingResponse:
    return StreamingResponse(
        _chunks(stream),
        media_type="application/octet-stream",  # always saved, never opened as a page
        headers={
            "Content-Length": str(size_bytes),
            "Content-Disposition": (
                f"attachment; filename*=UTF-8''{quote(filename, safe='')}"
            ),
            "X-Content-Type-Options": "nosniff",
        },
    )


def _chunks(stream: BinaryIO) -> Iterator[bytes]:
    with stream:
        while chunk := stream.read(_CHUNK):
            yield chunk
