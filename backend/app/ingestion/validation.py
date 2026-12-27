"""Checks every file must pass before anything is stored."""

import io
import re
from collections.abc import Sequence
from pathlib import PurePosixPath

from app.config import MB, Settings
from app.ingestion.errors import IngestionError
from app.ingestion.file_types import FILE_TYPES, FileType
from app.ingestion.incoming import IncomingFile

# Sent when the client does not know the type; the content check decides.
_UNKNOWN_MIME_TYPES = {"", "application/octet-stream"}
# Control characters and unpaired surrogates, which databases may refuse.
UNSAFE_NAME_CHARS = re.compile(r"[\x00-\x1f\x7f\ud800-\udfff]")


def validate(incoming: IncomingFile, settings: Settings) -> FileType:
    """Return the file's type, or raise IngestionError. Never alters the file."""
    _check_name(incoming.filename)

    extension = PurePosixPath(incoming.filename).suffix.lower()
    file_type = next(
        (
            t
            for t in FILE_TYPES
            if t.extension == extension and t.name in settings.allowed_file_types
        ),
        None,
    )
    if file_type is None:
        allowed = ", ".join(sorted(settings.allowed_file_types))
        raise IngestionError(
            "unsupported_file_type", f"Unsupported file type. Allowed: {allowed}."
        )

    mime = (incoming.content_type or "").split(";")[0].strip().lower()
    if mime not in _UNKNOWN_MIME_TYPES and mime not in file_type.mime_types:
        raise IngestionError(
            "invalid_mime_type",
            f"The declared content type does not match a {extension} file.",
        )

    size = incoming.stream.seek(0, io.SEEK_END)
    if size == 0:
        raise IngestionError("empty_file", "The file is empty.")
    if size > settings.max_file_size_bytes:
        raise IngestionError(
            "file_too_large",
            f"The file exceeds the {settings.max_file_size_bytes} byte limit.",
        )

    file_type.check_content(incoming.stream, settings)
    return file_type


def check_upload(
    incoming: IncomingFile, formats: Sequence[str], max_bytes: int
) -> None:
    """The frontend's own checks and messages, before ``validate`` reads the content."""
    if PurePosixPath(incoming.filename).suffix.lower().removeprefix(".") not in formats:
        *names, last = (name.upper() for name in formats)
        raise IngestionError(
            "unsupported_file_type",
            f"This file type is not supported. Use {', '.join(names)} or {last}.",
        )
    size = incoming.stream.seek(0, io.SEEK_END)
    if size == 0:
        raise IngestionError("empty_file", "The file is empty.")
    if size > max_bytes:
        raise IngestionError(
            "file_too_large", f"The file is larger than the {max_bytes / MB:g} MB limit."
        )


def _check_name(filename: str) -> None:
    if not filename or len(filename) > 255 or UNSAFE_NAME_CHARS.search(filename):
        raise IngestionError("invalid_filename", "The filename is not valid.")
