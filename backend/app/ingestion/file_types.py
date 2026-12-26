"""Supported file types.

To add a format: add an entry here (with a content check), register a parser in
``parsers.py``, and allow its name in ``Settings.allowed_file_types``.
"""

import zipfile
import zlib
from dataclasses import dataclass
from typing import BinaryIO, Callable

from app.config import Settings
from app.ingestion.errors import IngestionError
from app.ingestion.text import detect_encoding

# Formats that could otherwise slip through as "text".
_NON_TEXT_SIGNATURES = (b"%PDF-", b"PK\x03\x04", b"{\\rtf", b"\x89PNG", b"\xff\xd8\xff")


def _check_text(stream: BinaryIO, _settings: Settings) -> None:
    stream.seek(0)
    if stream.read(8).startswith(_NON_TEXT_SIGNATURES) or not detect_encoding(stream):
        raise IngestionError(
            "invalid_signature", "The file's content is not readable text."
        )


def _check_xlsx(stream: BinaryIO, settings: Settings) -> None:
    stream.seek(0)
    if stream.read(4) != b"PK\x03\x04":
        raise IngestionError(
            "invalid_signature",
            "The file is not a valid .xlsx workbook. Password-protected and "
            "older .xls files are not supported.",
        )
    try:
        with zipfile.ZipFile(stream) as archive:
            if not {"[Content_Types].xml", "xl/workbook.xml"} <= set(archive.namelist()):
                raise IngestionError(
                    "invalid_signature", "The file is not an Excel workbook."
                )
            expanded = sum(entry.file_size for entry in archive.infolist())
            if expanded > settings.max_xlsx_uncompressed_bytes:
                raise IngestionError(
                    "file_too_large", "The workbook is too large once expanded."
                )
            damaged = archive.testzip() is not None
    except (zipfile.BadZipFile, zlib.error, EOFError, RuntimeError, ValueError, OSError):
        damaged = True
    if damaged:
        raise IngestionError("corrupted_file", "The workbook is damaged.")


@dataclass(frozen=True)
class FileType:
    name: str
    extension: str
    mime_types: frozenset[str]
    check_content: Callable[[BinaryIO, Settings], None]


FILE_TYPES = (
    FileType(
        "csv",
        ".csv",
        # Windows browsers report CSV as vnd.ms-excel when Excel is installed.
        frozenset(
            {"text/csv", "application/csv", "text/plain", "application/vnd.ms-excel"}
        ),
        _check_text,
    ),
    FileType(
        "xlsx",
        ".xlsx",
        frozenset(
            {"application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"}
        ),
        _check_xlsx,
    ),
    FileType("txt", ".txt", frozenset({"text/plain"}), _check_text),
)
