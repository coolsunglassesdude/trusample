"""Describes the structure of a table without storing any of its values.

Findings are observations for the researcher, not data-quality verdicts. Deciding
whether something is a problem belongs to the validation engine.
"""

import re
from collections import Counter
from typing import Any

from pydantic import BaseModel

from app.dataset.reading import FORMULA_WITHOUT_RESULT, Table, is_blank
from app.dataset.values import Clue, Kind, classify
from app.project_brain.errors import InvalidError

MAX_COLUMNS = 1000
MAX_NAME_LENGTH = 255
_UNIT = re.compile(r"(.*\S)\s*[(\[]([^()\[\]]{1,50})[)\]]\s*", re.DOTALL)


class ColumnProfile(BaseModel):
    position: int  # from 1; the reliable identifier, as names can repeat
    name: str | None  # exactly as written; null if blank
    possible_unit: str | None  # taken from the name, e.g. "Height (cm)"
    blank_count: int
    value_counts: dict[Kind, int]


class Finding(BaseModel):
    code: str
    message: str
    column_position: int | None = None  # null when it concerns the whole table
    count: int | None = None
    first_row: int | None = None


class Inspection(BaseModel):
    row_count: int  # rows below the header that contain at least one value
    columns: list[ColumnProfile]
    findings: list[Finding]


class _Tally:
    """Counts occurrences and remembers where the first one was."""

    def __init__(self) -> None:
        self.count = 0
        self.first_row: int | None = None

    def add(self, row: int, count: int = 1) -> None:
        self.count += count
        self.first_row = self.first_row or row


class _Column:
    def __init__(self) -> None:
        self.kinds: Counter[Kind] = Counter()
        self.clues: dict[Clue, _Tally] = {}
        self.missing_results = _Tally()

    def add(self, value: Any, row: int) -> None:
        if value is FORMULA_WITHOUT_RESULT:
            self.missing_results.add(row)
            return
        kind, clue = classify(value)
        self.kinds[kind] += 1
        if clue:
            self.clues.setdefault(clue, _Tally()).add(row)


def inspect_table(table: Table, *, max_cells: int) -> Inspection:
    names = [_column_name(value) for value in table.header]
    columns = [_Column() for _ in names]
    uneven, blank_rows = _Tally(), _Tally()
    row_count = cells = pending_blanks = 0

    for number, row in table.rows:
        cells += len(row) or 1
        if cells > max_cells:
            raise InvalidError(
                "dataset_too_large", f"The table has more than {max_cells} cells."
            )
        filled = [(i, value) for i, value in enumerate(row) if not is_blank(value)]
        if not filled:
            pending_blanks += 1  # only counts if more data follows
            continue
        if pending_blanks:
            blank_rows.add(number - pending_blanks, pending_blanks)
            pending_blanks = 0
        row_count += 1
        if table.fixed_width and len(row) != len(table.header):
            uneven.add(number)
        _check_width(filled[-1][0] + 1)
        while len(columns) <= filled[-1][0]:
            columns.append(_Column())
            names.append(None)
        for index, value in filled:
            columns[index].add(value, number)

    # Ignore unnamed, empty columns at the end, such as from a trailing comma.
    while names[-1] is None and not _has_content(columns[-1]):
        names.pop()
        columns.pop()
    _check_width(len(columns))

    return Inspection(
        row_count=row_count,
        columns=[
            ColumnProfile(
                position=position,
                name=name,
                possible_unit=split_unit(name)[1],
                blank_count=row_count
                - column.kinds.total()
                - column.missing_results.count,
                value_counts={kind: column.kinds[kind] for kind in Kind},
            )
            for position, (name, column) in enumerate(zip(names, columns), start=1)
        ],
        findings=[
            *_table_findings(row_count, uneven, blank_rows),
            *_name_findings(names),
            *(
                finding
                for position, column in enumerate(columns, start=1)
                for finding in _value_findings(position, column)
            ),
        ],
    )


def _check_width(columns: int) -> None:
    if columns > MAX_COLUMNS:
        raise InvalidError(
            "dataset_too_large", f"The table has more than {MAX_COLUMNS} columns."
        )


def _column_name(value: Any) -> str | None:
    if value is FORMULA_WITHOUT_RESULT or is_blank(value):
        return None
    name = str(value)
    if len(name) > MAX_NAME_LENGTH:
        raise InvalidError(
            "invalid_column_name",
            f"A column name exceeds {MAX_NAME_LENGTH} characters. "
            "Check that the header row is correct.",
        )
    return name


def split_unit(name: str | None) -> tuple[str, str | None]:
    """Split "Height (cm)" into "Height" and "cm"."""
    match = _UNIT.fullmatch(name or "")
    if match and match[2].strip():
        return match[1], match[2].strip()
    return name or "", None


def _has_content(column: _Column) -> bool:
    return bool(column.kinds or column.missing_results.count)


def _table_findings(row_count: int, uneven: _Tally, blank_rows: _Tally):
    if row_count == 0:
        yield Finding(code="no_data_rows", message="There are no rows below the header.")
    if uneven.count:
        yield Finding(
            code="uneven_rows",
            message="Some rows have more or fewer values than the header.",
            count=uneven.count,
            first_row=uneven.first_row,
        )
    if blank_rows.count:
        yield Finding(
            code="blank_rows",
            message="There are blank rows between rows of data.",
            count=blank_rows.count,
            first_row=blank_rows.first_row,
        )


def _name_findings(names: list[str | None]):
    keys = [name.strip().casefold() if name else None for name in names]
    repeats = Counter(keys)
    for position, key in enumerate(keys, start=1):
        if key is None:
            yield Finding(
                code="blank_column_name",
                message="This column has no name.",
                column_position=position,
            )
        elif repeats[key] > 1:
            yield Finding(
                code="repeated_column_name",
                message="Another column has the same name.",
                column_position=position,
            )


def _value_findings(position: int, column: _Column):
    def finding(code: str, message: str, tally: _Tally) -> Finding:
        return Finding(
            code=code,
            message=message,
            column_position=position,
            count=tally.count,
            first_row=tally.first_row,
        )

    clues = column.clues
    unclear = clues.get(Clue.UNCLEAR_ORDER)
    # If every other date shows the same order, the unclear ones are settled.
    settled = (Clue.DAY_FIRST in clues) != (Clue.MONTH_FIRST in clues)
    if unclear and not settled:
        yield finding(
            "ambiguous_dates",
            "Some dates could be read as day/month or month/day.",
            unclear,
        )
    if Clue.DAY_FIRST in clues and Clue.MONTH_FIRST in clues:
        yield finding(
            "mixed_date_order",
            "Some dates put the day first and others the month.",
            min(
                clues[Clue.DAY_FIRST],
                clues[Clue.MONTH_FIRST],
                key=lambda tally: tally.count,
            ),
        )
    if comma := clues.get(Clue.COMMA_NUMBER):
        yield finding(
            "comma_numbers",
            "Some numbers contain a comma, which could mark decimals or thousands.",
            comma,
        )
    if column.missing_results.count:
        yield finding(
            "formula_without_result",
            "Some Excel formulas have no saved result. Open and save the file in "
            "Excel, then upload it again.",
            column.missing_results,
        )
