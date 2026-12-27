"""Finds the confirmed column that a word in the methodology means.

Only columns that a researcher confirmed are used. If the words fit none of them, or more
than one, the check is reported as not performed.
"""

import datetime as dt
import re
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass
from functools import cached_property

from app.checks.table import CheckedTable, Column
from app.checks.wording import listing, singular
from app.database.models import RequirementType
from app.dataset.names import to_words
from app.dataset.preparation import PreparedKind
from app.validation.findings import plain_label


class Unclear(Exception):
    """A requirement can't be checked with certainty. Says why, for the researcher."""

    def __init__(self, reason: str, column: Column | None = None):
        super().__init__(reason)
        self.reason = reason
        self.column = column


@dataclass(frozen=True)
class Requirement:
    kind: RequirementType
    statement: str
    interpretation: dict | None


@dataclass(frozen=True)
class CheckedData:
    table: CheckedTable
    # The confirmed columns by variable. A variable never has two.
    columns: Mapping[str, Column]
    requirements: tuple[Requirement, ...]

    def find(self, phrase: str) -> tuple[str, Column]:
        """The variable that a phrase such as "soil cores" names."""
        found = self.find_all(phrase)
        if len(found) > 1:
            raise Unclear(
                f'"{phrase}" could mean {listing(found)}, so it is not clear which column '
                "to check."
            )
        return found[0], self.columns[found[0]]

    def find_all(self, phrase: str) -> list[str]:
        """The variables with this name, or else those that share its last words.

        "Dry mass" can mean both "Shoot dry mass" and "Root dry mass".
        """
        words = key_of(phrase)
        keys = {variable: key_of(variable) for variable in self.columns}
        same = [v for v, key in keys.items() if key == words]
        longer = [v for v, key in keys.items() if key[-len(words) :] == words]
        shorter = [v for v, key in keys.items() if words[-len(key) :] == key]
        found = same or longer or shorter
        if not found:
            raise Unclear(f'No column is confirmed as "{phrase}".')
        if not same and not longer:
            self._check_modifiers(phrase, words[: -len(keys[found[0]])])
        return found

    def _check_modifiers(self, phrase: str, words: tuple[str, ...]) -> None:
        """ "Control plants" are not all plants if "control" is a label in the data."""
        for column in self.columns.values():
            if column.kind is PreparedKind.AS_WRITTEN and any(
                singular(plain_label(column.texts[i] or "")) in words
                for i in column.present
            ):
                raise Unclear(
                    f'"{phrase}" seems to mean only some of the rows, and it is not clear '
                    "which."
                )

    def find_grouping(self, phrase: str) -> tuple[str, Column]:
        """Also finds "Survey month" for "survey"."""
        words = key_of(phrase)
        dated = [v for v in self.columns if _without_time_unit(key_of(v)) == words]
        if len(dated) == 1:
            return dated[0], self.columns[dated[0]]
        return self.find(phrase)

    def find_mentioned(self, statement: str) -> tuple[str, Column]:
        """The only variable whose whole name is in the statement."""
        words = " ".join(key_of(statement))
        found = [v for v in self.columns if f" {' '.join(key_of(v))} " in f" {words} "]
        # "Caffeine concentration" says more than "Concentration".
        found = [
            v
            for v in found
            if not any(v != o and set(key_of(v)) < set(key_of(o)) for o in found)
        ]
        if len(found) != 1:
            raise Unclear("The statement does not clearly name one confirmed column.")
        return found[0], self.columns[found[0]]

    @cached_property
    def experimental_unit(self) -> tuple[str, Column] | None:
        """What is measured repeatedly, such as "Larva". Known from the sample size."""
        found: dict[str, Column] = {}
        for requirement in self.requirements:
            what = (requirement.interpretation or {}).get("of")
            if requirement.kind is RequirementType.SAMPLE_SIZE and what:
                try:
                    variable, column = self.find(what)
                except Unclear:
                    continue
                found[variable] = column
        return next(iter(found.items())) if len(found) == 1 else None

    @cached_property
    def clock(self) -> "Clock":
        """The only confirmed column that tells when each record was made."""
        clocks = [
            clock
            for variable, column in self.columns.items()
            if (clock := _read_clock(variable, column))
        ]
        if not clocks:
            raise Unclear("No confirmed column tells when each record was made.")
        if len(clocks) > 1:
            names = listing(clock.column.name for clock in clocks)
            raise Unclear(f"Several confirmed columns hold times: {names}.")
        return clocks[0]


# Names


_ID_WORDS = {"id", "ids", "identifier", "number", "no", "nr", "code", "name", "label"}


def key_of(name: str) -> tuple[str, ...]:
    """The words that must be the same for two names to mean the same."""
    words = tuple(singular(word) for word in to_words(name) or (name.casefold(),))
    return tuple(word for word in words if word not in _ID_WORDS) or words


# Times


_UNIT_NAMES = {
    "second": "second", "sec": "second", "s": "second",
    "minute": "minute", "min": "minute",
    "hour": "hour", "hr": "hour", "h": "hour",
    "day": "day", "d": "day",
    "week": "week", "wk": "week",
    "month": "month", "year": "year", "yr": "year",
}  # fmt: skip
_SECONDS = {"second": 1, "minute": 60, "hour": 3600, "day": 86400, "week": 604800}
_MONTHS = {"month": 1, "year": 12}
_COUNTED_FROM = {"after", "since", "post", "from"}
# "Harvest day" is a time, but "light hours" is an amount.
_OCCASIONS = {
    "survey", "sampling", "sample", "harvest", "measurement", "observation", "experiment",
    "study", "trial", "recording", "imaging", "treatment", "experimental", "elapsed",
}  # fmt: skip
_YEAR_AND_MONTH = re.compile(r"(\d{4})-(0[1-9]|1[0-2])")
_START = dt.datetime(1, 1, 1)


@dataclass(frozen=True)
class Clock:
    variable: str
    column: Column
    # The unit of the numbers in the column. None if it holds dates.
    unit: str | None
    # Only for dates. Numbers are in the column's own values.
    dates: dict[int, dt.datetime]
    is_counted_from_start: bool  # such as "days after sowing"

    @property
    def is_date_only(self) -> bool:
        return not self.unit and all(d.time() == dt.time() for d in self.dates.values())

    def read(self, unit: str) -> dict[int, float]:
        """When each row was recorded, in ``unit``. Rows without a usable time are left out.

        Dates are counted in whole calendar months and years.
        """
        if self.unit:
            return self._read_numbers(unit)
        if unit in _MONTHS:
            return {
                i: float(d.year * 12 + d.month if unit == "month" else d.year)
                for i, d in self.dates.items()
            }
        if self.is_date_only and _SECONDS[unit] < _SECONDS["day"]:
            raise Unclear(
                f"{self.column.name} holds dates without a time of day, so {unit}s cannot "
                "be checked.",
                self.column,
            )
        if self.column.kind is PreparedKind.AS_WRITTEN:
            raise Unclear(
                f"{self.column.name} holds months, so {unit}s cannot be checked.",
                self.column,
            )
        return {
            i: (d - _START.replace(tzinfo=d.tzinfo)).total_seconds() / _SECONDS[unit]
            for i, d in self.dates.items()
        }

    def _read_numbers(self, unit: str) -> dict[int, float]:
        family = _SECONDS if self.unit in _SECONDS else _MONTHS
        if unit not in family:
            raise Unclear(
                f"{self.column.name} counts {self.unit}s, which cannot be compared with "
                f"{unit}s exactly.",
                self.column,
            )
        scale = family[self.unit] / family[unit]
        return {
            i: round(value * scale, 9)
            for i, value in enumerate(self.column.values)
            if value is not None
        }


def _read_clock(variable: str, column: Column) -> Clock | None:
    if column.kind is PreparedKind.DATE:
        dates = {i: v for i, v in enumerate(column.values) if v is not None}
        return Clock(variable, column, None, dates, False) if dates else None
    if column.kind is PreparedKind.NUMBER:
        for name in (variable, column.name):
            unit, is_counted = _time_unit(name)
            if unit:
                return Clock(variable, column, unit, {}, is_counted)
        return None
    months = {}
    for index in column.present:
        match = _YEAR_AND_MONTH.fullmatch((column.texts[index] or "").strip())
        if match:
            months[index] = dt.datetime(int(match[1]), int(match[2]), 1)
    if months and len(months) * 2 > len(column.present):
        return Clock(variable, column, None, months, False)
    return None


def _time_unit(name: str) -> tuple[str | None, bool]:
    """The unit in "Minute", "Days after sowing", "Harvest day" or "Time (h)"."""
    words = [singular(word) for word in re.findall(r"[^\W_]+", name.casefold())]
    words = [word for word in words if word not in _ID_WORDS]
    if not words:
        return None, False
    first, last = _UNIT_NAMES.get(words[0]), _UNIT_NAMES.get(words[-1])
    if len(words) == 1:
        return (first if len(words[0]) > 1 else None), False
    if first and words[1] in _COUNTED_FROM:
        return first, True
    if last and all(w in _OCCASIONS or w in ("time", "point") for w in words[:-1]):
        return last, "elapsed" in words
    return None, False


def _without_time_unit(words: tuple[str, ...]) -> tuple[str, ...]:
    return words[:-1] if len(words) > 1 and words[-1] in _UNIT_NAMES else words


def group_rows(
    column: Column, rows: Iterable[int], key: Callable[[str], str] = plain_label
) -> dict[str, list[int]]:
    """Rows by label. Capitals and extra spaces make no difference."""
    groups: dict[str, list[int]] = {}
    for index in rows:
        if text := column.texts[index]:
            groups.setdefault(key(text), []).append(index)
    return groups
