"""Text extraction from PDFs.

A PDF stores positioned characters, not sentences. Text is read in the order it is
stored, which has NOT been validated for two-column pages: their columns may be mixed.
There is no OCR.
"""

import logging
import math
import re
import threading
import zlib
from collections import Counter
from dataclasses import dataclass
from typing import BinaryIO

from pypdf import PageObject, PdfReader
from pypdf.generic import ArrayObject, DictionaryObject, StreamObject

from app.config import Settings
from app.ingestion.errors import ParseError
from app.ingestion.passages import (
    Block,
    ExtractedDocument,
    Issue,
    Passage,
    build_passages,
    has_unreadable_characters,
    is_known_heading,
    make_storable,
)

_MAX_HEADING_CHARACTERS = 150
_MAX_HEADING_LINES = 3
_NUMBERED = re.compile(r"\d{1,2}(?:\.\d{1,2})*\.?\s+[^\W\d_]")
_EMPHASIS = re.compile(r"bold|black|heavy|demi|italic|oblique", re.IGNORECASE)
# Pages with an image and less text than this are probably scans with a stamp.
_LITTLE_TEXT = 100


class _WarningCounter(logging.Handler):
    """Counts pypdf's warnings, which are its only sign that it skipped something.

    They are never logged, because they can quote the document.
    """

    def __init__(self) -> None:
        super().__init__(logging.WARNING)
        self._counts = threading.local()

    def emit(self, _record: logging.LogRecord) -> None:
        self._counts.value = self.count + 1

    @property
    def count(self) -> int:
        """Warnings so far in the current thread."""
        return getattr(self._counts, "value", 0)


_warnings = _WarningCounter()
_pypdf_logger = logging.getLogger("pypdf")
_pypdf_logger.addHandler(_warnings)
_pypdf_logger.propagate = False


@dataclass(frozen=True)
class _Line:
    text: str
    size: float
    is_emphasised: bool


@dataclass(frozen=True)
class _Page:
    lines: list[_Line]
    has_image: bool
    is_complete: bool

    @property
    def text(self) -> str:
        return "".join(line.text for line in self.lines)


def extract_pdf(stream: BinaryIO, settings: Settings) -> ExtractedDocument:
    reader = PdfReader(stream)
    if reader.is_encrypted and not reader.decrypt(""):
        raise ParseError(
            "The PDF is password-protected. Upload a copy without a password.",
            "password_protected",
        )
    page_count = len(reader.pages)
    if page_count > settings.max_document_pages:
        raise ParseError(
            f"The PDF has more than {settings.max_document_pages:,} pages, so its "
            "text was not extracted.",
            "document_too_large",
        )

    pages: list[_Page | None] = []  # None: the page could not be read
    characters = 0
    for number in range(page_count):
        try:
            page = _read_page(reader.pages[number])
        except Exception:  # malformed input can raise almost anything
            page = None
        pages.append(page)
        characters += len(page.text) if page else 0
        if characters > settings.max_document_characters:
            raise ParseError.too_long(settings.max_document_characters)

    if not any(page and page.text.strip() for page in pages):
        _raise_no_text(pages)
    return ExtractedDocument(
        _passages(pages), _issues(reader, stream, pages), {"page_count": page_count}
    )


def _raise_no_text(pages: list[_Page | None]) -> None:
    if any(page and page.has_image for page in pages):
        raise ParseError(
            "The PDF contains images but no readable text. It is probably a scan, "
            "and scans are not supported.",
            "scanned_document",
        )
    if any(page is None or not page.is_complete for page in pages):
        raise ParseError("The PDF could not be read. It may be damaged.")
    raise ParseError(
        "No text was found in the PDF. Its pages may be blank or drawn as shapes.",
        "empty_document",
    )


def _read_page(page: PageObject) -> _Page:
    pieces: list[tuple[str, float, float, bool]] = []

    def visit(text, _cm, matrix, font, font_size) -> None:
        if text:
            size = abs(font_size) * math.hypot(matrix[2], matrix[3])
            name = str((font or {}).get("/BaseFont", ""))
            height = math.copysign(matrix[5], matrix[5] * matrix[3])  # may be flipped
            pieces.append((text, size, height, _EMPHASIS.search(name) is not None))

    warnings_before = _warnings.count
    plain = page.extract_text(visitor_text=visit) or ""
    is_complete = _warnings.count == warnings_before and _content_is_complete(page)
    if _squash("".join(piece[0] for piece in pieces)) != _squash(plain):
        # Styles are only a bonus: never lose text because of them.
        pieces = [(plain, 0.0, 0.0, False)]
    return _Page(_lines(pieces), _has_image(page), is_complete)


def _squash(text: str) -> str:
    return "".join(text.split())


def _lines(pieces: list[tuple[str, float, float, bool]]) -> list[_Line]:
    """Join the pieces into lines, writing raised small text as ``10^3``."""
    lines: list[_Line] = []
    text = ""
    styles: Counter[tuple[float, bool]] = Counter()
    base: tuple[float, float] | None = None  # size and height of the text before
    was_raised = False

    def finish() -> None:
        nonlocal text, base
        size, is_emphasised = styles.most_common(1)[0][0] if styles else (0.0, False)
        lines.append(_Line(make_storable(text), size, is_emphasised))
        text, base = "", None
        styles.clear()

    for content, size, height, is_emphasised in pieces:
        for part in re.findall(r"[^\n]*\n|[^\n]+", content):
            written = part.strip()
            if written:
                is_small = base is not None and size < 0.8 * base[0]
                shift = height - base[1] if base else 0.0
                if is_small and 0.1 * base[0] < shift < base[0]:
                    if not was_raised:
                        text = text.rstrip() + "^"
                        part = part.lstrip()
                    was_raised = True
                else:
                    was_raised = False
                    # After a subscript, keep comparing with the full-size text.
                    if not (is_small and -base[0] < shift < 0):
                        base = (size, height)
                styles[(round(size, 1), is_emphasised)] += len(written)
            text += part
            if part.endswith("\n"):
                finish()
    if text:
        finish()
    return lines


def _passages(pages: list[_Page | None]) -> list[Passage]:
    sizes: Counter[float] = Counter()
    for page in pages:
        for line in page.lines if page else ():
            sizes[line.size] += len(line.text.strip())
    body_size = sizes.most_common(1)[0][0]
    repeated = _repeated_lines(pages)

    passages: list[Passage] = []
    section = None
    for number, page in enumerate(pages, start=1):
        if page:
            found, section = build_passages(
                _blocks(page.lines, body_size, repeated), page=number, section=section
            )
            passages.extend(found)
    return passages


def _repeated_lines(pages: list[_Page | None]) -> set[str]:
    """Journal headers and footers, which appear on several pages."""
    seen = Counter(
        text
        for page in pages
        if page
        for text in {_pattern(x.text) for x in page.lines}
    )
    return {text for text, count in seen.items() if count > 1}


def _pattern(text: str) -> str:
    return re.sub(r"\d+", "#", " ".join(text.split()))


def _blocks(lines: list[_Line], body_size: float, repeated: set[str]) -> list[Block]:
    """Mark the headings, joining one that runs over several lines."""
    blocks: list[Block] = []
    previous: _Line | None = None  # the last line, if it was a heading
    joined = 0
    for line in lines:
        # Repeated lines stay in the text, but are not headings.
        is_repeated = _pattern(line.text) in repeated and not is_known_heading(
            line.text
        )
        if is_repeated or not _is_heading(line, body_size, continues=previous):
            blocks.append(Block(line.text))
            previous = previous if not line.text.strip() else None
            continue
        starts_new = _NUMBERED.match(line.text.strip()) or is_known_heading(line.text)
        same_style = previous and (previous.size, previous.is_emphasised) == (
            line.size,
            line.is_emphasised,
        )
        if (
            same_style
            and not starts_new
            and joined < _MAX_HEADING_LINES
            and blocks[-1].is_heading
        ):
            blocks[-1] = Block(blocks[-1].text + line.text, is_heading=True)
            joined += 1
        else:
            blocks.append(Block(line.text, is_heading=True))
            joined = 1
        previous = line
    return blocks


def _is_heading(line: _Line, body_size: float, *, continues: _Line | None) -> bool:
    """A best guess, since PDFs do not say which lines are headings."""
    text = line.text.strip()
    if not any(c.isalpha() for c in text) or len(text) > _MAX_HEADING_CHARACTERS:
        return False
    if is_known_heading(text):
        return True
    if text.endswith((".", ",", ";")):
        return False
    is_larger = body_size > 0 and line.size >= 1.15 * body_size
    if is_larger and sum(c.isalpha() for c in text) >= 3:
        return True
    if not line.is_emphasised:
        return False
    # Bold or italics alone is not enough: table headers often use them too.
    return _NUMBERED.match(text) is not None or (
        continues is not None
        and continues.is_emphasised
        and continues.size == line.size
        and _NUMBERED.match(continues.text.strip()) is not None
        and len(continues.text.strip()) > 50
    )


def _issues(
    reader: PdfReader, stream: BinaryIO, pages: list[_Page | None]
) -> list[Issue]:
    def numbers(matches) -> list[int]:
        return [n for n, page in enumerate(pages, start=1) if matches(page)]

    issues = []
    if not _has_end_marker(stream) or _declared_pages(reader) > len(pages):
        issues.append(
            Issue(
                "file_may_be_incomplete",
                "The PDF seems to be cut off or damaged, so some pages may be missing.",
            )
        )
    checks = [
        (
            "unreadable_pages",
            "These pages could not be read.",
            lambda p: p is None or not (p.text.strip() or p.is_complete),
        ),
        (
            "partly_unreadable_pages",
            "Parts of these pages may be missing. Check them against the original.",
            lambda p: p and p.text.strip() and not p.is_complete,
        ),
        (
            "pages_without_text",
            "No text was found on these pages. They may be blank or scanned.",
            lambda p: p and p.is_complete and not p.text.strip(),
        ),
        (
            "pages_mostly_images",
            "These pages are mostly images, whose text was not read.",
            lambda p: p and p.has_image and 0 < len(_squash(p.text)) < _LITTLE_TEXT,
        ),
    ]
    for code, message, matches in checks:
        if found := numbers(matches):
            issues.append(Issue(code, message, found))
    if found := numbers(lambda p: p and has_unreadable_characters(p.text)):
        issues.append(Issue.unreadable_characters(found))
    if _has_form_fields(reader):
        issues.append(
            Issue(
                "form_fields_not_read",
                "The PDF has form fields. What was typed into them was not read.",
            )
        )
    return issues


def _content_is_complete(page: PageObject) -> bool:
    """Notice missing or cut-off content, which pypdf skips without a warning."""
    contents = page.get("/Contents")
    contents = contents.get_object() if contents is not None else None
    if contents is None:
        return "/Contents" not in page
    parts = contents if isinstance(contents, ArrayObject) else [contents]
    for part in parts:
        part = part.get_object()
        if not isinstance(part, StreamObject):
            return False
        filters = part.get("/Filter")
        filters = filters.get_object() if filters is not None else None
        if filters == "/FlateDecode" or filters == ["/FlateDecode"]:
            if not _is_whole_zlib_stream(part._data):
                return False
    return True


def _is_whole_zlib_stream(data: bytes) -> bool:
    decompressor = zlib.decompressobj()
    try:
        while data and not decompressor.eof:
            decompressor.decompress(data, 1024 * 1024)  # output is thrown away
            data = decompressor.unconsumed_tail
    except zlib.error:
        return False
    return decompressor.eof


def _has_image(page: PageObject) -> bool:
    return _resources_have_image(page.get("/Resources"), depth=3)


def _resources_have_image(resources, depth: int) -> bool:
    resources = resources.get_object() if resources is not None else None
    if not isinstance(resources, DictionaryObject) or depth == 0:
        return False
    objects = resources.get("/XObject")
    objects = objects.get_object() if objects is not None else None
    if not isinstance(objects, DictionaryObject):
        return False
    for item in objects.values():
        item = item.get_object()
        if isinstance(item, DictionaryObject) and (
            item.get("/Subtype") == "/Image"
            or _resources_have_image(item.get("/Resources"), depth - 1)
        ):
            return True
    return False


def _has_end_marker(stream: BinaryIO) -> bool:
    size = stream.seek(0, 2)
    stream.seek(max(0, size - 2048))
    return b"%%EOF" in stream.read()


def _declared_pages(reader: PdfReader) -> int:
    try:
        return int(reader.root_object["/Pages"]["/Count"])
    except Exception:  # damaged: the other checks still apply
        return 0


def _has_form_fields(reader: PdfReader) -> bool:
    try:
        form = reader.root_object.get("/AcroForm")
        return bool(form and form.get_object().get("/Fields"))
    except Exception:
        return False
