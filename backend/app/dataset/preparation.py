"""Builds the working copy: typed values for validation, held only in memory.

The original file is only read, and the copy is rebuilt from it whenever needed.
Every change is recorded with its rows, and every original value is kept beside
the prepared one. A value that cannot be converted with certainty is not guessed
at: it becomes a problem, which is different from a blank.
"""

import datetime as dt
import logging
import math
import uuid
from collections.abc import Sequence
from dataclasses import dataclass, field
from enum import Enum
from typing import Any

from sqlalchemy.orm import Session

from app.config import Settings
from app.database.models import ColumnMapping, ColumnRole
from app.dataset.inspection import ColumnProfile
from app.dataset.mapping import MappingService, MappingView
from app.dataset.reading import FORMULA_WITHOUT_RESULT, Table, is_blank
from app.dataset.service import DatasetService
from app.dataset.values import Clue, Kind, classify, parse_date, parse_number
from app.ingestion.storage import OriginalStorage

logger = logging.getLogger(__name__)


class PreparedKind(str, Enum):
    NUMBER = "number"  # int or float
    DATE = "date"  # datetime
    AS_WRITTEN = "as_written"  # not converted


class ChangeCode(str, Enum):
    BLANK_ROWS_SKIPPED = "blank_rows_skipped"
    SHORT_ROWS_FILLED = "short_rows_filled"
    COLUMN_LEFT_OUT = "column_left_out"
    BLANK_TO_MISSING = "blank_to_missing"
    TEXT_TO_NUMBER = "text_to_number"
    TEXT_TO_DATE = "text_to_date"
    DATE_ORDER_APPLIED = "date_order_applied"
    SHORT_YEAR_EXPANDED = "short_year_expanded"


class Problem(str, Enum):
    NOT_A_NUMBER = "not_a_number"
    COMMA_NUMBER = "comma_number"
    NOT_A_DATE = "not_a_date"
    AMBIGUOUS_DATE = "ambiguous_date"
    MIXED_TIME_ZONES = "mixed_time_zones"
    FORMULA_WITHOUT_RESULT = "formula_without_result"


@dataclass(frozen=True)
class Change:
    code: ChangeCode
    column_position: int | None  # None when it concerns whole rows
    rows: list[int]  # every affected row, numbered as in the original


@dataclass(frozen=True)
class PreparedColumn:
    position: int
    name: str | None
    # None if undecided, or if the decision must be confirmed again.
    role: ColumnRole | None
    variable: str | None
    unit: str | None  # as confirmed; values are never converted between units
    kind: PreparedKind
    # These two lists line up with WorkingCopy.row_numbers. In ``values``, None
    # means blank, unless ``problems`` has an entry for the same index.
    originals: list[Any]
    values: list[Any]
    problems: dict[int, Problem]


@dataclass(frozen=True)
class WorkingCopy:
    dataset_id: uuid.UUID
    row_numbers: list[int]  # each row's number in the original file
    columns: list[PreparedColumn]
    changes: list[Change]


class PreparationService:
    """Callers must already have checked access to the project."""

    def __init__(self, session: Session, storage: OriginalStorage, settings: Settings):
        self._datasets = DatasetService(session, storage, settings)
        self._mappings = MappingService(session)

    def build(
        self,
        project_id: uuid.UUID,
        dataset_id: uuid.UUID,
        mapping: MappingView | None = None,
    ) -> WorkingCopy:
        """Pass ``mapping`` to use one that was already read."""
        mapping = mapping or self._mappings.get(project_id, dataset_id)
        columns = [
            (column.profile, None if column.needs_confirmation else column.mapping)
            for column in mapping.columns
        ]
        with self._datasets.open(project_id, dataset_id) as table:
            working_copy = prepare(dataset_id, table, columns)
        logger.info(
            "Working copy built dataset=%s rows=%d",
            dataset_id, len(working_copy.row_numbers),
        )
        return working_copy


def prepare(
    dataset_id: uuid.UUID,
    table: Table,
    columns: Sequence[tuple[ColumnProfile, ColumnMapping | None]],
) -> WorkingCopy:
    row_numbers, raw_columns, changes = load_rows(table, len(columns))
    prepared = []
    for (profile, mapping), originals in zip(columns, raw_columns):
        if mapping and mapping.role is ColumnRole.IGNORED:
            changes.append(Change(ChangeCode.COLUMN_LEFT_OUT, profile.position, []))
            continue
        conversion = convert(originals, mapping.role if mapping else None)
        prepared.append(
            PreparedColumn(
                position=profile.position,
                name=profile.name,
                role=mapping.role if mapping else None,
                variable=mapping.variable_name if mapping else None,
                unit=mapping.unit if mapping else None,
                kind=conversion.kind,
                originals=originals,
                values=conversion.values,
                problems=conversion.problems,
            )
        )
        changes += [
            Change(code, profile.position, [row_numbers[i] for i in indexes])
            for code, indexes in conversion.changed.items()
        ]
    return WorkingCopy(dataset_id, row_numbers, prepared, changes)


def load_rows(
    table: Table, width: int
) -> tuple[list[int], list[list[Any]], list[Change]]:
    """Read every row that has data, one list per column."""
    row_numbers: list[int] = []
    columns: list[list[Any]] = [[] for _ in range(width)]
    skipped: list[int] = []
    filled: list[int] = []
    pending_blanks: list[int] = []
    for number, row in table.rows:
        if all(is_blank(value) for value in row):
            pending_blanks.append(number)  # only matters if more data follows
            continue
        skipped += pending_blanks
        pending_blanks.clear()
        row_numbers.append(number)
        if table.fixed_width and len(row) < width:
            filled.append(number)
        for index, column in enumerate(columns):
            column.append(row[index] if index < len(row) else None)
    changes = [
        Change(code, None, rows)
        for code, rows in (
            (ChangeCode.BLANK_ROWS_SKIPPED, skipped),
            (ChangeCode.SHORT_ROWS_FILLED, filled),
        )
        if rows
    ]
    return row_numbers, columns, changes


@dataclass
class _Conversion:
    kind: PreparedKind
    values: list[Any]
    problems: dict[int, Problem] = field(default_factory=dict)
    changed: dict[ChangeCode, list[int]] = field(default_factory=dict)

    def set(self, index: int, value: Any, *codes: ChangeCode) -> None:
        self.values[index] = value
        for code in codes:
            self.changed.setdefault(code, []).append(index)

    def fail(self, index: int, problem: Problem) -> None:
        self.values[index] = None
        self.problems[index] = problem


def convert(originals: list[Any], role: ColumnRole | None) -> _Conversion:
    classified: dict[int, tuple[Kind, Clue | None]] = {}
    result = _Conversion(PreparedKind.AS_WRITTEN, list(originals))
    for index, value in enumerate(originals):
        if value is FORMULA_WITHOUT_RESULT:
            result.fail(index, Problem.FORMULA_WITHOUT_RESULT)
        elif value is None:
            continue
        elif is_blank(value):
            result.set(index, None, ChangeCode.BLANK_TO_MISSING)
        else:
            classified[index] = classify(value)

    result.kind = _choose_kind(role, list(classified.values()))
    if result.kind is PreparedKind.NUMBER:
        _convert_numbers(result, originals, classified)
    elif result.kind is PreparedKind.DATE:
        _convert_dates(result, originals, classified)
    return result


def _choose_kind(
    role: ColumnRole | None, classified: list[tuple[Kind, Clue | None]]
) -> PreparedKind:
    """Decide from the confirmed meaning first, then from the values.

    IDs, groups and undecided columns stay as written, so 007 is never made 7.
    """
    dates = sum(kind is Kind.DATE for kind, _ in classified)
    if role is ColumnRole.TIMESTAMP:
        return PreparedKind.DATE if dates else PreparedKind.AS_WRITTEN
    if role is ColumnRole.VARIABLE:
        numbers = sum(
            kind is Kind.NUMBER or clue is Clue.COMMA_NUMBER for kind, clue in classified
        )
        if numbers * 2 > len(classified):
            return PreparedKind.NUMBER
        if dates * 2 > len(classified):
            return PreparedKind.DATE
    return PreparedKind.AS_WRITTEN


def _convert_numbers(
    result: _Conversion,
    originals: list[Any],
    classified: dict[int, tuple[Kind, Clue | None]],
) -> None:
    for index, (kind, clue) in classified.items():
        value = originals[index]
        if clue is Clue.COMMA_NUMBER:
            result.fail(index, Problem.COMMA_NUMBER)
        elif kind is not Kind.NUMBER:
            result.fail(index, Problem.NOT_A_NUMBER)
        elif isinstance(value, str):
            number = parse_number(value)
            if math.isfinite(number):
                result.set(index, number, ChangeCode.TEXT_TO_NUMBER)
            else:
                result.fail(index, Problem.NOT_A_NUMBER)  # too large to represent


def _convert_dates(
    result: _Conversion,
    originals: list[Any],
    classified: dict[int, tuple[Kind, Clue | None]],
) -> None:
    clues = {clue for _, clue in classified.values()}
    # Unclear dates are read only if all the clear ones agree on the order.
    day_first = None
    if (Clue.DAY_FIRST in clues) != (Clue.MONTH_FIRST in clues):
        day_first = Clue.DAY_FIRST in clues

    dates: dict[int, dt.datetime] = {}
    codes: dict[int, list[ChangeCode]] = {}
    for index, (kind, clue) in classified.items():
        value = originals[index]
        if kind is not Kind.DATE:
            result.fail(index, Problem.NOT_A_DATE)
        elif not isinstance(value, str):
            if not isinstance(value, dt.datetime):
                value = dt.datetime.combine(value, dt.time())
            dates[index] = value
        elif clue is Clue.UNCLEAR_ORDER and day_first is None:
            result.fail(index, Problem.AMBIGUOUS_DATE)
        elif parsed := parse_date(value, day_first=day_first):
            dates[index] = parsed.value
            codes[index] = [ChangeCode.TEXT_TO_DATE]
            if clue is Clue.UNCLEAR_ORDER:
                codes[index].append(ChangeCode.DATE_ORDER_APPLIED)
            if parsed.short_year:
                codes[index].append(ChangeCode.SHORT_YEAR_EXPANDED)
        else:
            result.fail(index, Problem.NOT_A_DATE)  # such as an impossible time

    # Times with and without a zone cannot be compared with each other.
    mixed_zones = len({date.tzinfo is None for date in dates.values()}) > 1
    for index, date in dates.items():
        if mixed_zones and date.tzinfo is not None:
            result.fail(index, Problem.MIXED_TIME_ZONES)
        else:
            result.set(index, date, *codes.get(index, []))
