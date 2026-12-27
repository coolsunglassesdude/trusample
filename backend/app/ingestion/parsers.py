"""Parser selection.

These parsers confirm that a stored original can be read and describe its
structure. They only ever get a read-only stream. Column inspection and working
copies belong to the later dataset-preparation component.
"""

import csv
from collections.abc import Iterator
from typing import BinaryIO, Callable

from openpyxl import load_workbook

from app.config import Settings
from app.ingestion.docx_text import extract_docx
from app.ingestion.errors import ParseError
from app.ingestion.passages import ExtractedDocument, extract_txt
from app.ingestion.pdf_text import extract_pdf
from app.ingestion.text import open_text

_EXCEL_MAX_ROWS = 1_048_576

Parser = Callable[[BinaryIO], dict]
Extractor = Callable[[BinaryIO, Settings], ExtractedDocument]


def open_csv(
    stream: BinaryIO, header_row: int = 1
) -> tuple[Iterator[list[str]], str, str]:
    """Return the rows, encoding and delimiter of a CSV file.

    The delimiter is judged from the header, since title lines above it may not
    contain one.
    """
    text, encoding = open_text(stream)
    lines = (line for n, line in enumerate(text, 1) if n >= header_row and line.strip())
    delimiter = max(",;\t|", key=next(lines, "").count)  # ties resolve to the comma
    text.seek(0)
    return csv.reader(text, delimiter=delimiter, strict=True), encoding, delimiter


def parse_csv(stream: BinaryIO) -> dict:
    reader, encoding, delimiter = open_csv(stream)
    try:
        # Rows of uneven length are allowed: that is a finding for the
        # validation engine to report, not a reason to refuse the file.
        rows = sum(1 for row in reader if row)
    except csv.Error:
        raise ParseError("The CSV structure is malformed (check quotation marks).")
    return {
        "encoding": encoding,
        "delimiter": delimiter,
        "row_count_including_header": rows,
    }


def parse_xlsx(stream: BinaryIO) -> dict:
    workbook = load_workbook(stream, read_only=True, keep_links=False)
    sheets = []
    for sheet in workbook.worksheets:
        sheet.reset_dimensions()  # the declared size may be missing or wrong
        rows = 0
        for number, row in enumerate(sheet.iter_rows(values_only=True), start=1):
            if number > _EXCEL_MAX_ROWS:
                raise ParseError("A sheet has more rows than Excel allows.")
            rows += any(value is not None for value in row)
        sheets.append({"name": sheet.title, "row_count_including_header": rows})
    return {"sheets": sheets}


# Data files are only described here; their columns are read by app/dataset.
PARSERS: dict[str, Parser] = {"csv": parse_csv, "xlsx": parse_xlsx}

# Documents also give passages of text, which are saved.
EXTRACTORS: dict[str, Extractor] = {
    "pdf": extract_pdf,
    "docx": extract_docx,
    "txt": extract_txt,
}
