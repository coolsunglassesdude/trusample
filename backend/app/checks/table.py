"""What the checks work with: the data in memory, and the findings they report."""

from collections.abc import Collection, Iterable, Sequence
from dataclasses import dataclass, field
from functools import cached_property
from typing import Any

from app.checks.wording import describe_name, listing
from app.database.models import ColumnRole, Severity
from app.dataset.display import as_text
from app.dataset.names import detect_unit
from app.dataset.preparation import PreparedKind, Problem, convert, load_rows
from app.dataset.profile import is_missing
from app.dataset.reading import FORMULA_WITHOUT_RESULT, Table


@dataclass(frozen=True)
class Found:
    """A finding before it is saved. Rows are positions in ``CheckedTable.numbers``."""

    severity: Severity
    title: str
    description: str
    column: str | None = None
    rows: Sequence[int] = ()
    evidence: dict[str, str] = field(default_factory=dict)


@dataclass(frozen=True)
class Column:
    name: str
    originals: list[Any]
    kind: PreparedKind
    # Numbers or dates if most values are, else as written. Nothing is guessed: a value
    # that can't be read is None here and in ``problems``.
    values: list[Any]
    problems: dict[int, Problem]

    @cached_property
    def texts(self) -> list[str | None]:
        """As written. None if the value is missing."""
        texts = (as_text(value) for value in self.originals)
        return [None if is_missing(text) else text for text in texts]

    @cached_property
    def label(self) -> str:
        return describe_name(self.name)

    @cached_property
    def unit(self) -> str | None:
        """Only what the column's name says."""
        return detect_unit(self.name)

    @property
    def present(self) -> list[int]:
        return [i for i, text in enumerate(self.texts) if text is not None]


@dataclass(frozen=True)
class CheckedTable:
    numbers: list[int]  # each row's number in the file, where the header is usually 1
    columns: list[Column]


def read_table(table: Table, names: Sequence[str]) -> CheckedTable:
    numbers, raw_columns, _ = load_rows(table, len(names))
    return CheckedTable(
        numbers, [read_column(name, raw) for name, raw in zip(names, raw_columns)]
    )


def read_column(name: str, originals: list[Any]) -> Column:
    known = [
        None
        if value is not FORMULA_WITHOUT_RESULT and is_missing(as_text(value))
        else value
        for value in originals
    ]
    # This role only means that numbers and dates are read where most values are such.
    conversion = convert(known, ColumnRole.VARIABLE)
    return Column(
        name, originals, conversion.kind, conversion.values, conversion.problems
    )


def row_text(table: CheckedTable, rows: Collection[int]) -> str:
    """Such as "Row 12" or "Rows 12 and 13"."""
    numbers = [table.numbers[i] for i in rows]
    return f"{'Row' if len(numbers) == 1 else 'Rows'} {listing(numbers)}"


def values_text(column: Column, rows: Iterable[int]) -> str:
    """The different values in these rows, as they are written."""
    return listing(dict.fromkeys(column.texts[i] or "" for i in rows))
