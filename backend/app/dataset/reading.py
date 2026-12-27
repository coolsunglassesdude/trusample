"""Reads a table from a stored original, one row at a time.

Values are returned exactly as the file holds them. Nothing is converted, filled
in or treated as missing: a group labelled "None" stays the text "None".
"""

import re
import zipfile
from collections.abc import Iterator, Sequence
from contextlib import contextmanager
from dataclasses import dataclass
from typing import Any, BinaryIO

from openpyxl import load_workbook

from app.ingestion.parsers import open_csv
from app.project_brain.errors import InvalidError

DATASET_FILE_TYPES = ("csv", "xlsx")

# Stands in for an Excel formula whose result was never saved in the file.
FORMULA_WITHOUT_RESULT = object()

_FORMULA_TAG = re.compile(rb"<(?:\w{1,20}:)?f[ />]")
_CHUNK = 1024 * 1024


@dataclass
class Table:
    sheet_name: str | None
    header: Sequence[Any]
    # (row number, values). Rows are numbered from 1, as in Excel. In a CSV a
    # quoted value spanning several lines still counts as one row.
    rows: Iterator[tuple[int, Sequence[Any]]]
    # CSV rows should all have the header's length. Excel simply omits blanks.
    fixed_width: bool


@contextmanager
def open_table(
    stream: BinaryIO, file_type: str, *, sheet_name: str | None, header_row: int
) -> Iterator[Table]:
    if file_type == "csv":
        if sheet_name is not None:
            raise InvalidError("sheet_not_found", "A CSV file has no sheets.")
        rows, _, _ = open_csv(stream, header_row)
        yield _table(rows, None, header_row, fixed_width=True)
        return

    workbooks = [_open_workbook(stream, results=True)]
    try:
        sheet = _choose_sheet(workbooks[0], sheet_name)
        rows = _sheet_rows(sheet)
        if _has_formulas(stream):
            workbooks.append(_open_workbook(stream, results=False))
            rows = _mark_missing_results(
                rows, _sheet_rows(workbooks[1][sheet.title])
            )
        yield _table(rows, sheet.title, header_row, fixed_width=False)
    finally:
        for workbook in workbooks:
            workbook.close()


NO_TABLE = "No table was found. The file needs a header row and at least one data row."


def locate_table(stream: BinaryIO, file_type: str) -> tuple[str | None, int]:
    """The sheet and header row of the only table: the first row that has a value.

    A workbook with data in several sheets is refused, because choosing one would be a
    guess.
    """
    if file_type == "csv":
        found = {None: _first_row(open_csv(stream)[0])}
    else:
        workbook = _open_workbook(stream, results=True)
        try:
            found = {s.title: _first_row(_sheet_rows(s)) for s in workbook.worksheets}
        finally:
            workbook.close()
    tables = [(sheet, row) for sheet, row in found.items() if row]
    if not tables:
        raise InvalidError("no_table", NO_TABLE)
    if len(tables) > 1:
        names = ", ".join(sheet for sheet, _ in tables)
        raise InvalidError(
            "several_sheets",
            f"This workbook has data in more than one sheet: {names}. Save the sheet you "
            "need as its own file, and upload that as a new version.",
        )
    return tables[0]


def _first_row(rows: Iterator[Sequence[Any]]) -> int | None:
    return next(
        (n for n, row in enumerate(rows, 1) if not all(is_blank(v) for v in row)), None
    )


def is_blank(value: Any) -> bool:
    return value is None or (isinstance(value, str) and not value.strip())


def _table(
    rows: Iterator[Sequence[Any]],
    sheet_name: str | None,
    header_row: int,
    *,
    fixed_width: bool,
) -> Table:
    numbered = enumerate(rows, start=1)
    header = next((row for number, row in numbered if number == header_row), None)
    if header is None or all(is_blank(value) for value in header):
        raise InvalidError(
            "header_row_not_found", f"Row {header_row} has no column names."
        )
    return Table(sheet_name, header, numbered, fixed_width)


def _open_workbook(stream: BinaryIO, *, results: bool):
    # results=True gives saved formula results; False gives the formulas.
    return load_workbook(stream, read_only=True, data_only=results, keep_links=False)


def _choose_sheet(workbook, sheet_name: str | None):
    sheets = {sheet.title: sheet for sheet in workbook.worksheets}
    if sheet_name is None and len(sheets) == 1:
        return next(iter(sheets.values()))
    if sheet_name in sheets:
        return sheets[sheet_name]
    code = "sheet_required" if sheet_name is None else "sheet_not_found"
    raise InvalidError(code, f"Choose one of these sheets: {', '.join(sheets)}.")


def _sheet_rows(sheet) -> Iterator[Sequence[Any]]:
    sheet.reset_dimensions()  # the declared size may be missing or wrong
    return sheet.iter_rows(values_only=True)


def _has_formulas(stream: BinaryIO) -> bool:
    """Look for formula tags, so most workbooks need only be read once."""
    with zipfile.ZipFile(stream) as archive:
        for name in archive.namelist():
            if not name.startswith("xl/worksheets/"):
                continue
            with archive.open(name) as part:
                tail = b""
                while chunk := part.read(_CHUNK):
                    if _FORMULA_TAG.search(tail + chunk):
                        return True
                    tail = chunk[-32:]  # a tag may span two chunks
    return False


def _mark_missing_results(
    results: Iterator[Sequence[Any]], formulas: Iterator[Sequence[Any]]
) -> Iterator[Sequence[Any]]:
    for result_row, formula_row in zip(results, formulas):
        yield [
            FORMULA_WITHOUT_RESULT if result is None and formula is not None else result
            for result, formula in zip(result_row, formula_row)
        ]
