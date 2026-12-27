"""Describes a table for the researcher: its size, and what each column contains.

Only column names and counts are kept. Nothing is changed, filled in or judged.
"""

from collections import Counter
from collections.abc import Iterator, Sequence
from dataclasses import replace
from typing import Any, Literal

from pydantic import BaseModel

from app.dataset.display import as_text
from app.dataset.inspection import Inspection, inspect_table
from app.dataset.names import detect_unit, display_names
from app.dataset.reading import FORMULA_WITHOUT_RESULT, Table, is_blank
from app.dataset.values import Kind, classify

# Counted as missing, as in the frontend, but always shown as they are written.
_MISSING_WORDS = {"na", "n/a", "nan", "null"}


def is_missing(text: str | None) -> bool:
    return text is None or text.strip().lower() in _MISSING_WORDS


ColumnType = Literal["number", "date", "text", "mixed", "empty"]


class ProfiledColumn(BaseModel):
    name: str
    type: ColumnType
    missing: int
    unique: int
    unit: str | None


class TableProfile(BaseModel):
    row_count: int  # rows without any value are not counted
    missing_values: int
    duplicate_rows: int
    skipped_rows: int  # rows without any value, between rows that have some
    missing_results: int  # Excel formulas whose result was never saved
    columns: list[ProfiledColumn]


def profile_table(table: Table, *, max_cells: int) -> tuple[Inspection, TableProfile]:
    """Read the table once, for both descriptions of it."""
    watcher = _Watcher()
    inspection = inspect_table(
        replace(table, rows=watcher.watch(table.rows)), max_cells=max_cells
    )
    names = display_names([column.name for column in inspection.columns])
    watched = watcher.columns
    watched += [_Column() for _ in names[len(watched) :]]
    columns = [
        ProfiledColumn(
            name=name,
            type=column.type,
            missing=watcher.row_count - column.kinds.total(),
            unique=len(column.values),
            unit=detect_unit(name),
        )
        for name, column in zip(names, watched)
    ]
    blank = next((f for f in inspection.findings if f.code == "blank_rows"), None)
    return inspection, TableProfile(
        row_count=watcher.row_count,
        missing_values=sum(column.missing for column in columns),
        duplicate_rows=watcher.row_count - len(watcher.rows),
        skipped_rows=blank.count if blank else 0,
        missing_results=watcher.missing_results,
        columns=columns,
    )


def data_rows(table: Table) -> Iterator[Sequence[Any]]:
    """The rows that contain a value, in file order."""
    for _, row in table.rows:
        if not all(is_blank(value) for value in row):
            yield row


class _Column:
    def __init__(self) -> None:
        self.kinds: Counter[Kind] = Counter()
        self.values: set[str] = set()

    def add(self, value: Any, text: str) -> None:
        self.kinds[classify(value)[0]] += 1
        self.values.add(text)

    @property
    def type(self) -> ColumnType:
        total = self.kinds.total()
        numbers, dates = self.kinds[Kind.NUMBER], self.kinds[Kind.DATE]
        if not total:
            return "empty"
        if numbers == total:
            return "number"
        if dates == total:
            return "date"
        return "mixed" if numbers + dates else "text"


class _Watcher:
    """Counts while another function reads the rows, so they are read only once."""

    def __init__(self) -> None:
        self.row_count = 0
        self.missing_results = 0
        self.rows: set[tuple[str | None, ...]] = set()
        self.columns: list[_Column] = []

    def watch(
        self, rows: Iterator[tuple[int, Sequence[Any]]]
    ) -> Iterator[tuple[int, Sequence[Any]]]:
        for number, row in rows:
            yield number, row  # the reader stops here if the table is too large
            if not all(is_blank(value) for value in row):
                self._add(row)

    def _add(self, row: Sequence[Any]) -> None:
        self.row_count += 1
        self.missing_results += sum(value is FORMULA_WITHOUT_RESULT for value in row)
        self.columns += [_Column() for _ in row[len(self.columns) :]]
        texts = [as_text(value) for value in row]
        for column, value, text in zip(self.columns, row, texts):
            if not is_missing(text):
                column.add(value, text)
        while texts and texts[-1] is None:  # a short row equals a padded one
            texts.pop()
        self.rows.add(tuple(texts))
