"""Splits document text into passages that keep their location, and reads plain text.

Passages are derived from the original and can be rebuilt from it at any time (see
``app.rebuild_passages``). Increase EXTRACTION_VERSION when a change to extraction
alters its results, so older passages can be recognised.
"""

import re
from collections.abc import Iterable
from dataclasses import dataclass, field
from typing import BinaryIO

from app.config import Settings
from app.ingestion.errors import ParseError
from app.ingestion.text import open_text

EXTRACTION_VERSION = 1
MAX_PASSAGE_CHARACTERS = 2000
MAX_SECTION_CHARACTERS = 500

# Headings that papers commonly use without any number.
_KNOWN_HEADING = re.compile(
    r"(?:\d{1,2}(?:\.\d{1,2})*\.?\s+)?(?:abstract|summary|introduction|background|"
    r"(?:materials?|patients|subjects|participants) and methods?|methods?|methodology|"
    r"experimental(?: (?:design|procedures?|section))?|study design|"
    r"statistical analys[ie]s|data analys[ie]s|data collection|participants|"
    r"procedures?|results?|results and discussion|discussion|limitations|"
    r"conclusions?|references|bibliography|acknowledge?ments?|"
    r"supplementary (?:materials?|information)|appendix(?: [a-z0-9])?)\s*:?",
    re.IGNORECASE,
)
# Unknown characters and font-specific symbols, except Word's two usual bullets.
_UNREADABLE = re.compile(r"[\ufffd\ue000-\uf0a6\uf0a8-\uf0b6\uf0b8-\uf8ff]")
_LINE = re.compile(r"[^\r\n]*(?:\r\n|\r|\n)|[^\r\n]+")


@dataclass(frozen=True)
class Block:
    """A line, paragraph or table. ``text`` includes its own line ending."""

    text: str
    is_heading: bool = False
    is_table: bool = False  # kept apart, and never split inside a row
    line: int | None = None


@dataclass(frozen=True)
class Passage:
    text: str
    page: int | None = None
    line: int | None = None
    section: str | None = None


@dataclass(frozen=True)
class Issue:
    """Something the researcher should know about an otherwise readable document."""

    code: str
    message: str
    pages: list[int] | None = None

    @classmethod
    def unreadable_characters(cls, pages: list[int] | None = None) -> "Issue":
        return cls(
            "unreadable_characters",
            "Some characters could not be recognised. Check symbols, units and numbers "
            "against the original.",
            pages,
        )


@dataclass(frozen=True)
class ExtractedDocument:
    passages: list[Passage]
    issues: list[Issue] = field(default_factory=list)
    details: dict = field(default_factory=dict)  # facts about this file type

    def summary(self) -> dict:
        """Counts and issues only; never the text itself."""
        return {
            **self.details,
            "character_count": sum(len(p.text) for p in self.passages),
            "passage_count": len(self.passages),
            "extraction_version": EXTRACTION_VERSION,
            "issues": [
                {"code": i.code, "message": i.message, "pages": i.pages}
                for i in self.issues
            ],
        }


def is_known_heading(line: str) -> bool:
    return _KNOWN_HEADING.fullmatch(line.strip()) is not None


def make_storable(text: str) -> str:
    """Replace what databases refuse (NUL, unpaired surrogates) with U+FFFD."""
    text = text.encode("utf-16-le", "surrogatepass").decode("utf-16-le", "replace")
    return text.replace("\x00", "\ufffd")


def has_unreadable_characters(text: str) -> bool:
    """Whether some characters have no known meaning, such as custom symbols."""
    return _UNREADABLE.search(text) is not None


def build_passages(
    blocks: Iterable[Block], *, page: int | None = None, section: str | None = None
) -> tuple[list[Passage], str | None]:
    """Return the passages, and the section still open at the end.

    Joining the passages gives back exactly the text of the blocks.
    """
    passages: list[Passage] = []
    buffer = ""
    line: int | None = None
    only_headings = True

    def flush() -> None:
        nonlocal buffer, line, only_headings
        if buffer.strip():
            label = section[:MAX_SECTION_CHARACTERS] if section else None
            passages.append(Passage(buffer, page, line, label))
            buffer, line, only_headings = "", None, True

    for block in blocks:
        if block.is_heading:
            if not only_headings:
                flush()
            section = " ".join(block.text.split())
        elif block.is_table and not only_headings:
            flush()
        for piece in _pieces(block):
            if len(buffer) + len(piece) > MAX_PASSAGE_CHARACTERS:
                flush()
            if line is None and piece.strip():
                line = block.line
            buffer += piece
        if block.is_table:
            flush()
        elif block.text.strip() and not block.is_heading:
            only_headings = False
    flush()

    if buffer and passages:  # trailing blank lines
        last = passages[-1]
        passages[-1] = Passage(last.text + buffer, last.page, last.line, last.section)
    return passages, section


def _pieces(block: Block) -> Iterable[str]:
    if block.is_table:
        yield from block.text.splitlines(keepends=True)
        return
    text = block.text
    while len(text) > MAX_PASSAGE_CHARACTERS:
        window = text[:MAX_PASSAGE_CHARACTERS]
        cut = max(window.rfind("\n"), window.rfind(" ")) + 1
        cut = cut or MAX_PASSAGE_CHARACTERS
        yield text[:cut]
        text = text[cut:]
    yield text


def extract_txt(stream: BinaryIO, settings: Settings) -> ExtractedDocument:
    reader, encoding = open_text(stream)
    text = reader.read(settings.max_document_characters + 1)
    if len(text) > settings.max_document_characters:
        raise ParseError.too_long(settings.max_document_characters)
    if not text.strip():
        raise ParseError("The document contains no text.", "empty_document")

    text = make_storable(text)
    passages, _ = build_passages(
        Block(line, is_heading=is_known_heading(line), line=number)
        for number, line in enumerate(_LINE.findall(text), start=1)
    )
    issues = [Issue.unreadable_characters()] if has_unreadable_characters(text) else []
    return ExtractedDocument(passages, issues, {"encoding": encoding})
