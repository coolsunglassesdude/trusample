"""Supported file types.

To add a format: add an entry here (with a content check), register a parser or a
text extractor in ``parsers.py``, and allow its name in ``Settings.allowed_file_types``.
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
    _check_signature(
        stream,
        b"PK\x03\x04",
        "The file is not a valid .xlsx workbook. Password-protected and "
        "older .xls files are not supported.",
    )
    _check_office_archive(stream, settings, "workbook", "xl/workbook.xml", "an Excel")


def _check_docx(stream: BinaryIO, settings: Settings) -> None:
    _check_signature(
        stream,
        b"PK\x03\x04",
        "The file is not a valid .docx document. Password-protected and "
        "older .doc files are not supported.",
    )
    # Not "word/document.xml": some versions of Word name the main part differently.
    _check_office_archive(stream, settings, "document", "word/", "a Word")


def _check_pdf(stream: BinaryIO, _settings: Settings) -> None:
    stream.seek(0)
    # PDF readers accept a few stray bytes before the header.
    if b"%PDF-" not in stream.read(1024):
        raise IngestionError("invalid_signature", "The file is not a PDF.")


def _check_signature(stream: BinaryIO, signature: bytes, message: str) -> None:
    stream.seek(0)
    if stream.read(len(signature)) != signature:
        raise IngestionError("invalid_signature", message)


def _check_office_archive(
    stream: BinaryIO, settings: Settings, noun: str, required: str, kind: str
) -> None:
    try:
        with zipfile.ZipFile(stream) as archive:
            names = archive.namelist()
            if "[Content_Types].xml" not in names or not any(
                name.startswith(required) for name in names
            ):
                raise IngestionError(
                    "invalid_signature", f"The file is not {kind} {noun}."
                )
            expanded = sum(entry.file_size for entry in archive.infolist())
            if expanded > settings.max_xlsx_uncompressed_bytes:
                raise IngestionError(
                    "file_too_large", f"The {noun} is too large once expanded."
                )
            damaged = archive.testzip() is not None
    except (zipfile.BadZipFile, zlib.error, EOFError, RuntimeError, ValueError, OSError):
        damaged = True
    if damaged:
        raise IngestionError("corrupted_file", f"The {noun} is damaged.")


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
    FileType("pdf", ".pdf", frozenset({"application/pdf"}), _check_pdf),
    FileType(
        "docx",
        ".docx",
        frozenset(
            {"application/vnd.openxmlformats-officedocument.wordprocessingml.document"}
        ),
        _check_docx,
    ),
)
