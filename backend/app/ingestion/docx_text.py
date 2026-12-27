"""Text extraction from Word documents.

A .docx is a zip of XML files. It is read directly, with protection against malicious
XML, so that tracked changes and content controls are handled deliberately. Word
decides page breaks when it displays a document, so there are no page numbers.
"""

import posixpath
import re
import zipfile
from collections.abc import Iterable, Iterator
from typing import BinaryIO
from xml.etree.ElementTree import Element

from defusedxml.ElementTree import parse

from app.config import Settings
from app.ingestion.errors import ParseError
from app.ingestion.passages import (
    Block,
    ExtractedDocument,
    Issue,
    build_passages,
    has_unreadable_characters,
    make_storable,
)

# XML takes many times its own size in memory once parsed.
_MAX_PART_BYTES = 50 * 1024 * 1024

# The usual ("transitional") and "strict" namespaces of the same elements.
_WORD = (
    "http://schemas.openxmlformats.org/wordprocessingml/2006/main",
    "http://purl.oclc.org/ooxml/wordprocessingml/main",
)
_MATH = (
    "http://schemas.openxmlformats.org/officeDocument/2006/math",
    "http://purl.oclc.org/ooxml/officeDocument/math",
)
_COMPATIBILITY = "http://schemas.openxmlformats.org/markup-compatibility/2006"

_HEADING_STYLE = re.compile(r"(?:heading \d|title)", re.IGNORECASE)
_BODY_LEVEL = 9  # outline levels 0 to 8 are headings
_SKIPPED = {"w:pPr", "w:rPr", "w:instrText", "w:delText", "w:sdtPr", "w:softHyphen"}
_DELETED = {"w:del", "w:moveFrom"}
_INSERTED = {"w:ins", "w:moveTo"}
_CHARACTERS = {"w:tab": "\t", "w:br": "\n", "w:cr": "\n", "w:noBreakHyphen": "-"}
_NOTES = {"w:footnoteReference": "footnote", "w:endnoteReference": "endnote"}


def extract_docx(stream: BinaryIO, settings: Settings) -> ExtractedDocument:
    with zipfile.ZipFile(stream) as archive:
        document = _Document(archive)
        blocks = document.read()
        issues = document.issues()
        has_images = any("/media/" in name for name in archive.namelist())

    characters = sum(len(block.text) for block in blocks)
    if characters > settings.max_document_characters:
        raise ParseError.too_long(settings.max_document_characters)
    if not any(block.text.strip() for block in blocks):
        if has_images:
            raise ParseError(
                "The document contains images but no readable text. It is probably "
                "a scan, and scans are not supported.",
                "scanned_document",
            )
        raise ParseError("The document contains no text.", "empty_document")

    if any(has_unreadable_characters(block.text) for block in blocks):
        issues.append(Issue.unreadable_characters())
    passages, _ = build_passages(blocks)
    return ExtractedDocument(passages, issues)


def _name(element: Element) -> str:
    """``w:p`` for Word elements, ``m:…`` for equations, ``mc:…`` for alternatives."""
    if not isinstance(element.tag, str):  # a comment
        return ""
    namespace, _, name = element.tag.rpartition("}")
    namespace = namespace.lstrip("{")
    if namespace in _WORD:
        return f"w:{name}"
    if namespace in _MATH:
        return f"m:{name}"
    return f"mc:{name}" if namespace == _COMPATIBILITY else name


def _child(element: Element | None, *path: str) -> Element | None:
    for name in path:
        if element is None:
            return None
        element = next((c for c in element if _name(c) == name), None)
    return element


def _value(element: Element | None, name: str = "val") -> str | None:
    if element is None:
        return None
    return next(
        (v for k, v in element.attrib.items() if k.rpartition("}")[2] == name), None
    )


class _Document:
    def __init__(self, archive: zipfile.ZipFile):
        self._archive = archive
        self._main_part = self._find_main_part()
        self._related = self._relationships(self._main_part)
        self._heading_styles = self._find_heading_styles()
        self._note_ids: dict[str, list[str]] = {"footnote": [], "endnote": []}
        self._text_boxes: list[Element] = []
        self._found: set[str] = set()  # issue codes noticed while reading
        self._was_raised = False

    def read(self) -> list[Block]:
        body = _child(self._parse(self._main_part), "w:body")
        if body is None:
            raise ParseError("The document could not be read. It may be damaged.")
        blocks = list(self._blocks(body))
        for kind in ("footnote", "endnote"):
            blocks.extend(self._notes(kind))
        return blocks

    # Structure

    def _blocks(self, parent: Element) -> Iterator[Block]:
        for element in parent:
            name = _name(element)
            if name == "w:p":
                yield from self._paragraph(element)
            elif name == "w:tbl":
                yield from self._table(element)
            elif name in _DELETED:
                self._found.add("tracked_changes")
            elif name == "w:altChunk":
                self._found.add("embedded_content_not_read")
            elif name in {"m:oMathPara", "m:oMath"}:
                yield Block(self._equation() + "\n")
            elif name == "mc:AlternateContent":
                yield from self._blocks(self._alternative(element))
            elif name not in _SKIPPED:
                if name in _INSERTED:
                    self._found.add("tracked_changes")
                yield from self._blocks(element)  # e.g. a content control

    def _paragraph(self, paragraph: Element) -> Iterator[Block]:
        text = make_storable(self._text(paragraph))
        if text.strip():
            yield Block(text + "\n", is_heading=self._is_heading(paragraph))
        while self._text_boxes:
            yield from self._blocks(self._text_boxes.pop(0))

    def _table(self, table: Element) -> Iterator[Block]:
        rows = ["\t".join(self._cells(row)) for row in self._descend(table, "w:tr")]
        if any(row.strip() for row in rows):
            yield Block("".join(f"{row}\n" for row in rows), is_table=True)

    def _cells(self, row: Element) -> Iterator[str]:
        for cell in self._descend(row, "w:tc"):
            # A table row must stay on one line.
            yield " ".join(" ".join(b.text for b in self._blocks(cell)).split())
            span = _value(_child(cell, "w:tcPr", "w:gridSpan")) or "1"
            # Keep later cells under their own headers. Word allows 63 columns.
            yield from [""] * (min(int(span), 63) - 1 if span.isdigit() else 0)

    def _descend(self, parent: Element, wanted: str) -> Iterator[Element]:
        """Rows or cells, including those inside content controls."""
        for element in parent:
            name = _name(element)
            if name == wanted:
                properties = _child(element, "w:trPr")
                if _child(properties, "w:del") is not None:
                    self._found.add("tracked_changes")
                    continue
                if _child(properties, "w:ins") is not None:
                    self._found.add("tracked_changes")
                yield element
            elif name in {"w:sdt", "w:sdtContent", "w:customXml", "w:ins"}:
                yield from self._descend(element, wanted)

    def _notes(self, kind: str) -> Iterator[Block]:
        ids = self._note_ids[kind]
        if not ids:
            return
        by_id = {}
        for part in self._related.get(f"{kind}s", []):
            for note in self._parse(part):
                by_id[_value(note, "id")] = note
        yield Block(f"{kind.capitalize()}s\n", is_heading=True)
        for number, note_id in enumerate(ids, start=1):
            if note_id not in by_id:
                self._found.add("notes_missing")
                continue
            text = " ".join(b.text.strip() for b in self._blocks(by_id[note_id]))
            yield Block(f"[{kind} {number}] {text.strip()}\n")

    # Text inside a paragraph

    def _text(self, paragraph: Element) -> str:
        parts: list[str] = []
        self._collect(paragraph, parts)
        return "".join(parts)

    def _collect(self, parent: Element, parts: list[str]) -> None:
        for element in parent:
            name = _name(element)
            if name == "w:t":
                parts.append(element.text or "")
            elif name in _CHARACTERS:
                parts.append(_CHARACTERS[name])
            elif name == "w:r":
                self._run(element, parts)
            elif name == "w:sym":
                parts.append(self._symbol(element))
            elif name in _DELETED:
                self._found.add("tracked_changes")
            elif name in _NOTES:
                parts.append(self._note_marker(_NOTES[name], _value(element, "id")))
            elif name in {"m:oMathPara", "m:oMath"}:
                parts.append(self._equation())
            elif name == "w:txbxContent":
                self._text_boxes.append(element)
            elif name == "mc:AlternateContent":
                self._collect(self._alternative(element), parts)
            elif name not in _SKIPPED:
                if name in _INSERTED:
                    self._found.add("tracked_changes")
                self._collect(element, parts)

    def _run(self, run: Element, parts: list[str]) -> None:
        inner: list[str] = []
        self._collect(run, inner)
        text = "".join(inner)
        if not text:
            return
        position = _value(_child(run, "w:rPr", "w:vertAlign"))
        is_raised = position == "superscript" and not text.startswith("[")
        # Write "10" with a raised "3" as 10^3, not 103.
        if is_raised and not self._was_raised and parts and parts[-1][-1:].strip():
            text = f"^{text}"
        self._was_raised = is_raised
        parts.append(text)

    def _symbol(self, element: Element) -> str:
        # These use a font's own numbering, so the character is flagged as unreadable.
        try:
            return chr(int(_value(element, "char") or "", 16))
        except (ValueError, OverflowError):
            return "\ufffd"

    def _note_marker(self, kind: str, note_id: str | None) -> str:
        ids = self._note_ids[kind]
        if note_id is None:
            return ""
        if note_id not in ids:
            ids.append(note_id)
        return f"[{kind} {ids.index(note_id) + 1}]"

    def _equation(self) -> str:
        self._found.add("equations_not_read")
        return "[equation]"

    @staticmethod
    def _alternative(element: Element) -> Iterable[Element]:
        """The same content is stored several times for different Word versions."""
        return element[0] if len(element) else ()

    # Headings

    def _is_heading(self, paragraph: Element) -> bool:
        properties = _child(paragraph, "w:pPr")
        level = _value(_child(properties, "w:outlineLvl"))
        if level is not None:
            return level.isdigit() and int(level) < _BODY_LEVEL
        return _value(_child(properties, "w:pStyle")) in self._heading_styles

    def _find_heading_styles(self) -> set[str | None]:
        styles = {}
        for part in self._related.get("styles", []):
            for style in self._parse(part):
                if _name(style) == "w:style":
                    styles[_value(style, "styleId")] = (
                        _value(_child(style, "w:name")) or "",
                        _value(_child(style, "w:pPr", "w:outlineLvl")),
                        _value(_child(style, "w:basedOn")),
                    )

        def is_heading(style_id: str | None) -> bool:
            seen = set()
            while style_id in styles and style_id not in seen:
                seen.add(style_id)
                name, level, based_on = styles[style_id]
                if level is not None:
                    return level.isdigit() and int(level) < _BODY_LEVEL
                if _HEADING_STYLE.fullmatch(name):
                    return True
                style_id = based_on
            return False

        return {style_id for style_id in styles if is_heading(style_id)}

    # Files inside the archive

    def _find_main_part(self) -> str:
        parts = self._relationships("").get("officeDocument", [])
        if not parts:
            raise ParseError("The document could not be read. It may be damaged.")
        return parts[0]

    def _relationships(self, part: str) -> dict[str, list[str]]:
        """Files related to this one, by kind (styles, footnotes, header…)."""
        folder, name = posixpath.split(part)
        path = posixpath.join(folder, "_rels", f"{name}.rels")
        if path not in self._archive.namelist():
            return {}
        related: dict[str, list[str]] = {}
        for link in self._parse(path):
            if link.get("TargetMode") == "External":
                continue
            target = posixpath.normpath(
                posixpath.join("/", folder, link.get("Target", ""))
            ).lstrip("/")
            if target in self._archive.namelist():
                kind = link.get("Type", "").rpartition("/")[2]
                related.setdefault(kind, []).append(target)
        return related

    def _parse(self, part: str) -> Element:
        if self._archive.getinfo(part).file_size > _MAX_PART_BYTES:
            raise ParseError(
                "The document is too large to read, so its text was not extracted.",
                "document_too_large",
            )
        with self._archive.open(part) as content:
            return parse(content).getroot()

    # What was not read

    def issues(self) -> list[Issue]:
        if any(
            self._has_text(part)
            for kind in ("header", "footer")
            for part in self._related.get(kind, [])
        ):
            self._found.add("headers_footers_not_read")
        if any(self._has_text(part) for part in self._related.get("comments", [])):
            self._found.add("comments_not_read")
        return [Issue(c, message) for c, message in _MESSAGES if c in self._found]

    def _has_text(self, part: str) -> bool:
        return any(
            _name(e) == "w:t" and (e.text or "").strip()
            for e in self._parse(part).iter()
        )


_MESSAGES = (
    (
        "tracked_changes",
        "The document has tracked changes. Inserted text was included and deleted text "
        "was left out.",
    ),
    (
        "equations_not_read",
        "Equations were not read. Each one is marked [equation] in the text.",
    ),
    ("headers_footers_not_read", "Text in headers and footers was not read."),
    ("comments_not_read", "Comments were not read."),
    (
        "embedded_content_not_read",
        "The document includes another embedded document, which was not read.",
    ),
    ("notes_missing", "Some footnotes or endnotes could not be found."),
)
