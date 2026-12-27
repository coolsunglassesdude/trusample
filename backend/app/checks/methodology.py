"""Methodology-Based Validation: the data against requirements a researcher verified.

A check needs a requirement with one clear meaning, and columns that a researcher
confirmed. Whatever is unclear is reported for review with the reason. It never counts as
met, and never as an error.
"""

from collections import Counter, defaultdict
from collections.abc import Callable, Iterator, Sequence
from itertools import pairwise

from app.checks.general import SUGGESTION
from app.checks.table import Column, Found, row_text, values_text
from app.checks.variables import CheckedData, Clock, Requirement, Unclear, group_rows
from app.checks.wording import (
    count_of,
    in_text,
    listing,
    plain_number,
    plural,
    shown,
    singular,
)
from app.database.models import RequirementType, Severity
from app.dataset.preparation import PreparedKind
from app.documents.statements import list_variables
from app.validation.findings import plain_label
from app.validation.units import equivalent, possible_conversion

ERROR, WARNING = Severity.ERROR, Severity.WARNING
INFORMATION, NEEDS_REVIEW = Severity.INFORMATION, Severity.NEEDS_REVIEW

RULE = "Compares the dataset with a requirement you verified."

_KINDS = {
    RequirementType.SAMPLE_SIZE: "sample size",
    RequirementType.REQUIRED_VARIABLES: "required variables",
    RequirementType.GROUPS_CONDITIONS: "groups and conditions",
    RequirementType.MEASUREMENT_FREQUENCY: "measurement frequency",
    RequirementType.EXPERIMENT_DURATION: "experiment duration",
    RequirementType.MEASUREMENT_UNITS: "measurement units",
    RequirementType.EXPECTED_RANGES: "expected ranges",
}
# A time recorded for this share of the units was planned for all of them.
_MOST_UNITS = 0.75
_TINY = 1e-6


def check_requirement(requirement: Requirement, data: CheckedData) -> list[Found]:
    try:
        if (
            requirement.interpretation is None
            and requirement.kind is not RequirementType.REQUIRED_VARIABLES
        ):
            raise Unclear("The statement does not say one thing that a rule can check.")
        return list(_CHECKS[requirement.kind](requirement, data))
    except Unclear as problem:
        return [_not_checked(requirement.kind, problem)]


def _not_checked(kind: RequirementType, problem: Unclear, what: str = "") -> Found:
    return Found(
        NEEDS_REVIEW,
        f"The {_KINDS[kind]}{what} could not be checked",
        f"{problem.reason} Nothing was assumed, so this does not mean that the requirement "
        "is met or missed.",
        problem.column.name if problem.column else None,
        evidence={
            "Reason": problem.reason,
            SUGGESTION: "Compare the dataset with this requirement yourself, or confirm the "
            "column it needs and run the check again.",
        },
    )


def _met(
    title: str,
    description: str,
    column: Column | None,
    observed: str,
    doubts: Sequence[str] = (),
) -> Found:
    """``doubts`` are rows that could not be used, so that nobody can be sure."""
    evidence = {"Observed": observed}
    if doubts:
        evidence["Not checked"] = listing(doubts)
    return Found(
        NEEDS_REVIEW if doubts else INFORMATION,
        f"{title}, but not every row could be checked" if doubts else title,
        description,
        column.name if column else None,
        evidence=evidence,
    )


# Sample size


def _sample_size(requirement: Requirement, data: CheckedData) -> Iterator[Found]:
    wanted = requirement.interpretation or {}
    count = wanted["count"]
    if not wanted["of"]:
        raise Unclear("The statement does not say what was counted, such as plots.")
    variable, column = data.find(wanted["of"])
    noun = in_text(variable)
    blank = len(column.texts) - len(column.present)
    doubts = [f"{count_of(blank, 'row')} without a {noun}"] if blank else []

    if not wanted["per"]:
        found = len(group_rows(column, column.present))
        yield _compare_count(wanted, found, noun, column, doubts)
        return

    group_name, group_column = data.find_grouping(wanted["per"])
    if group_column is column:
        raise Unclear(f"{column.name} can't be counted for each of its own values.")
    unknown = len(group_column.texts) - len(group_column.present)
    if unknown:
        doubts.append(f"{count_of(unknown, 'row')} without a {in_text(group_name)}")
    counts = {
        shown(group_column.texts[rows[0]] or ""): len(group_rows(column, rows))
        for rows in group_rows(group_column, group_column.present).values()
    }
    if not counts:
        raise Unclear(f"{group_column.name} has no values.", group_column)
    fewer = {group: n for group, n in counts.items() if n < count}
    more = {group: n for group, n in counts.items() if n > count}
    each = f"for each {in_text(group_name)}"
    if fewer:
        yield Found(
            ERROR,
            f"{_only_group(group_name, fewer)} fewer than {count_of(count, noun)}",
            f"The methodology requires {count_of(count, noun)} {each}. "
            f"{count_of(len(fewer), 'group')} of {len(counts):,} "
            f"{'has' if len(fewer) == 1 else 'have'} fewer.",
            column.name,
            evidence={
                "Found": _counts_text(fewer),
                "Required": f"{count_of(count, noun)} {each}",
                SUGGESTION: "Check whether records are missing, or explain in the study "
                "record why there are fewer.",
            },
        )
    if more and not wanted["is_minimum"]:
        yield Found(
            WARNING,
            f"{_only_group(group_name, more)} more than {count_of(count, noun)}",
            f"The methodology states {count_of(count, noun)} {each}.",
            column.name,
            evidence={
                "Found": _counts_text(more),
                "Stated": f"{count_of(count, noun)} {each}",
                SUGGESTION: f"Check the {noun} IDs for typing errors.",
            },
        )
    if not fewer and (not more or wanted["is_minimum"]):
        yield _met(
            f"{count_of(min(counts.values()), f'unique {noun}')} or more found {each}"
            if more
            else f"{count_of(count, f'unique {noun}')} found {each}, as required",
            f"Every {in_text(group_name)} has the verified number of different "
            f"{noun} values.",
            column,
            _counts_text(counts),
            doubts,
        )


def _only_group(name: str, groups: dict[str, int]) -> str:
    """Such as "Treatment control has" or "3 treatment groups have"."""
    if len(groups) == 1:
        return f"{name} {next(iter(groups))} has"
    return f"{len(groups):,} {in_text(name)} groups have"


def _counts_text(counts: dict[str, int]) -> str:
    return listing(f"{group}: {number:,}" for group, number in counts.items())


def _compare_count(
    wanted: dict, found: int, noun: str, column: Column, doubts: list[str]
) -> Found:
    count = wanted["count"]
    is_enough = found == count or (found > count and wanted["is_minimum"])
    if is_enough:
        return _met(
            f"{count_of(found, f'unique {noun}')} found, as required",
            f"The number of different values in {column.name} matches the verified sample "
            "size.",
            column,
            count_of(found, noun),
            doubts,
        )
    difference = abs(found - count)
    evidence = {
        "Found": count_of(found, noun),
        "Required" if found < count else "Stated": count_of(count, noun),
    }
    if doubts:
        evidence["Not counted"] = listing(doubts)
    if found < count:
        return Found(
            ERROR,
            f"Only {found:,} of {count:,} required {noun} values found",
            f"{column.name} has {count_of(found, f'different {noun}')}, "
            f"{difference:,} fewer than the methodology requires. Rows are not counted, "
            f"because one {noun} can have several.",
            column.name,
            evidence=evidence
            | {
                SUGGESTION: "Check whether records are missing, and whether the same ID was "
                "used again in another group."
            },
        )
    return Found(
        WARNING,
        f"{count_of(found, f'unique {noun}')} found, {difference:,} more than stated",
        f"The methodology states {count_of(count, noun)}, and {column.name} has "
        f"{found:,} different values.",
        column.name,
        evidence=evidence | {SUGGESTION: f"Check the {noun} IDs for typing errors."},
    )


# Required variables


def _required_variables(requirement: Requirement, data: CheckedData) -> Iterator[Found]:
    names = list_variables(requirement.statement)
    missing = [name for name in names if name not in data.columns]
    for name in missing:
        yield Found(
            ERROR,
            f"No column is mapped to {name}",
            f"The methodology requires {name}, but no column was confirmed as {name} when "
            "this run started.",
            evidence={
                "Required variable": name,
                "Mapped column": "None",
                SUGGESTION: "Confirm the column that holds it, or upload a version of the "
                "dataset that has one.",
            },
        )
    empty = [n for n in names if n in data.columns and not data.columns[n].present]
    for name in empty:
        column = data.columns[name]
        yield Found(
            ERROR,
            f"No values were recorded for {name}",
            f"{column.name} is confirmed as {name}, but every row is blank.",
            column.name,
            range(len(column.texts)),
            {
                "Required variable": name,
                "Mapped column": column.name,
                SUGGESTION: "Add the values from the original records.",
            },
        )
    if names and not missing and not empty:
        yield _met(
            "The required variable has a column"
            if len(names) == 1
            else f"All {len(names)} required variables have a column",
            "Every variable named in this requirement has a confirmed column with values.",
            None,
            listing(f"{name}: {data.columns[name].name}" for name in names),
        )


# Groups and conditions


def _groups_conditions(requirement: Requirement, data: CheckedData) -> Iterator[Found]:
    wanted = requirement.interpretation or {}
    if wanted["factor"]:
        yield from _compare_levels(wanted, *data.find(wanted["factor"]))
    elif wanted["groups"]:
        column = _column_with_groups(wanted["groups"], data)
        names = {_group_key(name): name for name in wanted["groups"]}
        found = {
            _group_key(column.texts[rows[0]] or ""): rows
            for rows in group_rows(column, column.present).values()
        }
        yield from _compare_groups(column, names, found)
    else:
        variable, column = data.find_mentioned(requirement.statement)
        yield _count_groups(wanted["count"], variable, column)


def _group_key(text: str) -> str:
    return " ".join(singular(word) for word in plain_label(text).split())


def _column_with_groups(names: Sequence[str], data: CheckedData) -> Column:
    """The only confirmed column that holds at least half of these labels."""
    wanted = {_group_key(name) for name in names}
    scores = {}
    for column in data.columns.values():
        labels = {_group_key(column.texts[i] or "") for i in column.present}
        if len(wanted & labels) * 2 >= len(wanted):
            scores[column.name] = len(wanted & labels), column
    best = max((score for score, _ in scores.values()), default=0)
    found = [column for score, column in scores.values() if score == best]
    if not found:
        raise Unclear(f"No confirmed column holds the groups {listing(names)}.")
    if len(found) > 1:
        raise Unclear(
            f"Several confirmed columns hold these groups: {listing(c.name for c in found)}."
        )
    return found[0]


def _compare_levels(wanted: dict, variable: str, column: Column) -> Iterator[Found]:
    """Levels are numbers, so 0 and 0.0 are the same."""
    if column.kind is not PreparedKind.NUMBER:
        raise Unclear(f"Most values in {column.name} are not numbers.", column)
    _check_units(wanted["unit"], column)
    names = {f"{float(level.replace(',', '')):g}": level for level in wanted["groups"]}
    found: dict[str, list[int]] = defaultdict(list)
    for index, value in enumerate(column.values):
        if value is not None:
            found[f"{float(value):g}"].append(index)
    yield from _compare_groups(column, names, found, variable)


def _compare_groups(
    column: Column,
    names: dict[str, str],
    found: dict[str, list[int]],
    variable: str | None = None,
) -> Iterator[Found]:
    label = in_text(variable or column.label)
    missing = [name for key, name in names.items() if key not in found]
    extra = {
        shown(column.texts[rows[0]] or ""): rows
        for key, rows in found.items()
        if key not in names
    }
    stated = listing(names.values())
    extra_rows = sorted(i for rows in extra.values() for i in rows)
    if missing and extra and column.kind is not PreparedKind.NUMBER:
        # "unprotected" in the methodology can be "none" in the data.
        yield Found(
            NEEDS_REVIEW,
            f"Some {label} groups have other names than in the methodology",
            f"{listing(missing)} {'was' if len(missing) == 1 else 'were'} not found in "
            f"{column.name}, but it has {listing(extra)}, which the methodology does not "
            "name. They may mean the same.",
            column.name,
            extra_rows,
            {
                "Not found": listing(missing),
                "Not in the methodology": listing(extra),
                SUGGESTION: "If they mean the same, use the names from the methodology.",
            },
        )
        return
    if missing:
        yield Found(
            ERROR,
            f"{label[0].upper()}{label[1:]} {listing(missing)} "
            f"{'is' if len(missing) == 1 else 'are'} missing",
            f"The methodology names {stated}, but {column.name} has no rows for "
            f"{listing(missing)}.",
            column.name,
            evidence={
                "Missing": listing(missing),
                "Required": stated,
                SUGGESTION: "Check whether records are missing or were labelled "
                "differently.",
            },
        )
    if extra:
        yield Found(
            WARNING,
            f"{column.name} has {count_of(len(extra), 'group')} that the methodology does "
            "not name",
            f"{listing(extra)} {'is' if len(extra) == 1 else 'are'} not among {stated}.",
            column.name,
            extra_rows,
            {
                "Not in the methodology": listing(extra),
                "Named in the methodology": stated,
                SUGGESTION: "Check these labels for typing errors.",
            },
        )
    if not missing and not extra:
        blank = len(column.texts) - sum(map(len, found.values()))
        yield _met(
            f"{'Both' if len(names) == 2 else f'All {len(names)}'} {label} groups are present"
            if len(names) > 1
            else f"The {label} group is present",
            "Every group named in the methodology appears in the dataset, and no other.",
            column,
            stated,
            [f"{count_of(blank, 'row')} without a usable value"] if blank else [],
        )


def _count_groups(count: int, variable: str, column: Column) -> Found:
    if column.kind is PreparedKind.NUMBER:
        read = {
            i: f"{float(value):g}"
            for i, value in enumerate(column.values)
            if value is not None
        }
    else:
        read = {i: plain_label(column.texts[i] or "") for i in column.present}
    first = {key: i for i, key in reversed(list(read.items()))}
    found = len(first)
    observed = listing(column.texts[i] or "" for i in sorted(first.values()))
    label = in_text(variable)
    if found == count:
        blank = len(column.texts) - len(read)
        return _met(
            f"{count_of(found, f'{label} group')} found, as required",
            f"{column.name} has as many different values as the methodology requires.",
            column,
            observed,
            [f"{count_of(blank, 'row')} without a usable value"] if blank else [],
        )
    return Found(
        ERROR if found < count else WARNING,
        f"{count_of(found, f'{label} group')} found instead of {count:,}",
        f"The methodology states {count_of(count, 'group')}, and {column.name} has "
        f"{count_of(found, 'different value')}.",
        column.name,
        evidence={
            "Found": observed or "None",
            "Stated": count_of(count, "group"),
            SUGGESTION: "Check whether records are missing."
            if found < count
            else "Check these labels for typing errors.",
        },
    )


# Measurement frequency


def _measurement_frequency(
    requirement: Requirement, data: CheckedData
) -> Iterator[Found]:
    wanted = requirement.interpretation or {}
    every, unit = wanted["every"], wanted["unit"]
    if unit in ("month", "year") and every != int(every):
        raise Unclear("Parts of a month or year have no exact length.")
    clock = data.clock
    times = clock.read(unit)
    measured = [data.find(name)[1] for name in wanted["variables"]]
    with_value = {
        i for i in times if all(column.texts[i] is not None for column in measured)
    }
    if len({times[i] for i in with_value}) < 2:
        raise Unclear(
            f"{clock.column.name} has fewer than two different times with a value.",
            clock.column,
        )

    known = data.experimental_unit
    if known and known[1] is not clock.column:
        name, series = known[0], group_rows(known[1], times)
    else:
        name, series = None, {"": list(times)}
    schedule = _Schedule(clock, times, with_value, series, every, wanted["tolerance"])
    planned = f"every {unit if every == 1 else _interval(every, unit)}"

    missed = schedule.missed()
    if missed:
        yield _missed(missed, name, known and known[1], series, clock, planned)
    off = schedule.off_schedule()
    if off:
        yield _off_schedule(off, clock, wanted, planned)
    if missed or off:
        return

    doubts = []
    if unread := len(clock.column.texts) - len(times):
        doubts.append(f"{count_of(unread, 'row')} without a usable time")
    if known and (unnamed := len(times) - sum(map(len, series.values()))):
        doubts.append(f"{count_of(unnamed, 'row')} without a {in_text(known[0])}")
    if blank := schedule.planned_without_value():
        doubts.append(f"{count_of(blank, 'planned record')} without a value")
    if not known and max(Counter(times[i] for i in with_value).values()) > 1:
        doubts.append(
            "each unit by itself, because several rows have the same time and no "
            "confirmed column shows which unit they belong to"
        )
    yield _met(
        f"Measurements were recorded {planned}",
        f"No planned measurement is missing for any {in_text(name)}."
        if name
        else "The times in the dataset follow the verified interval.",
        clock.column,
        f"{count_of(len({times[i] for i in with_value}), 'different time')}"
        + (f" for {count_of(len(series), in_text(name))}" if name else ""),
        doubts,
    )


class _Schedule:
    """When each unit was measured, compared with a planned interval."""

    def __init__(
        self,
        clock: Clock,
        times: dict[int, float],
        with_value: set[int],
        series: dict[str, list[int]],
        every: float,
        tolerance: float | None,
    ):
        self._clock = clock
        self._times = times
        self._every = every
        self._allowed = (tolerance or 0) + _TINY * max(1, every)
        self._row_at = {
            key: {times[i]: i for i in reversed(rows) if i in with_value}
            for key, rows in series.items()
        }
        counts = Counter(time for found in self._row_at.values() for time in found)
        needed = max(2, len(series) * _MOST_UNITS)
        self._common = {time for time, n in counts.items() if n >= needed}
        # A row without a value at a planned time is a missing value, not a missing row.
        self._blank = {
            key: {
                times[i]: i
                for i in rows
                if i not in with_value
                and times[i] in self._common
                and times[i] not in self._row_at[key]
            }
            for key, rows in series.items()
        }

    def planned_without_value(self) -> int:
        return sum(map(len, self._blank.values()))

    def _gaps(self, key: str) -> Iterator[tuple[float, float]]:
        moments = sorted(self._row_at[key] | self._blank[key])
        yield from pairwise(moments)

    def missed(self) -> dict[str, list[str]]:
        """What is missing for each unit, in words."""
        missed: dict[str, list[str]] = {}
        for key in self._row_at:
            here = self._row_at[key].keys() | self._blank[key].keys()
            absent = sorted(self._common - here)
            found = []
            if absent:
                time_name = in_text(self._clock.variable)
                found.append(f"for {time_name} {listing(self._in_words(absent), 5)}")
            for start, end in self._gaps(key):
                is_explained = any(start < time < end for time in absent)
                if self._is_long(end - start) and not is_explained:
                    found.append(f"between {self._text(start)} and {self._text(end)}")
            if found:
                missed[key] = found
        return missed

    def off_schedule(self) -> dict[int, float]:
        """The interval before each row that came too early or too late."""
        return {
            (self._row_at[key] | self._blank[key])[end]: end - start
            for key in self._row_at
            for start, end in self._gaps(key)
            if abs(end - start - self._every) > self._allowed
            and not self._is_long(end - start)
        }

    def _is_long(self, gap: float) -> bool:
        """Whether at least one whole measurement is missing in between."""
        return gap >= max(1.5 * self._every, self._every + self._allowed)

    def _in_words(self, moments: list[float]) -> list[str]:
        """Such as "18 to 20" for times that follow each other."""
        runs: list[list[float]] = []
        for time in moments:
            if runs and abs(time - runs[-1][-1] - self._every) <= self._allowed:
                runs[-1].append(time)
            else:
                runs.append([time])
        return [
            self._text(run[0])
            if len(run) == 1
            else f"{self._text(run[0])} to {self._text(run[-1])}"
            for run in runs
        ]

    def _text(self, moment: float) -> str:
        """As the column writes it."""
        for found in self._row_at.values():
            if moment in found:
                return shown((self._clock.column.texts[found[moment]] or "").strip())
        blanks = (found[moment] for found in self._blank.values() if moment in found)
        return shown((self._clock.column.texts[next(blanks)] or "").strip())


def _missed(
    missed: dict[str, list[str]],
    name: str | None,
    units: Column | None,
    series: dict[str, list[int]],
    clock: Clock,
    planned: str,
) -> Found:
    suggestion = {
        SUGGESTION: "Add the records if they exist. Otherwise note why they are missing, and "
        "do not fill in values."
    }
    if name is None or units is None:
        [found] = missed.values()
        return Found(
            WARNING,
            f"No records {listing(found, 3)}",
            f"The methodology requires a measurement {planned}, but the dataset has none "
            f"{listing(found)}.",
            clock.column.name,
            evidence={"No records": listing(found), "Planned interval": planned}
            | suggestion,
        )
    unit_text = {
        key: shown((units.texts[series[key][0]] or "").strip()) for key in missed
    }
    if len(missed) == 1:
        [(key, found)] = missed.items()
        title = f"{name} {unit_text[key]} has no records {listing(found, 3)}"
    else:
        title = (
            f"Measurements are missing for {len(missed):,} of {len(series):,} "
            f"{plural(in_text(name))}"
        )
    return Found(
        WARNING,
        title,
        f"The methodology requires a measurement {planned}. These times are missing, "
        f"although most {plural(in_text(name))} have them or the interval requires them.",
        clock.column.name,
        evidence={
            "No records": listing(
                f"{unit_text[key]}: {listing(found, 5)}"
                for key, found in missed.items()
            ),
            "Planned interval": planned,
        }
        | suggestion,
    )


def _off_schedule(
    off: dict[int, float], clock: Clock, wanted: dict, planned: str
) -> Found:
    every, unit, tolerance = wanted["every"], wanted["unit"], wanted["tolerance"]
    is_clear = tolerance is not None or max(
        abs(gap - every) for gap in off.values()
    ) >= (every / 2)
    allowed = _interval(tolerance, unit) if tolerance is not None else "Not stated"
    return Found(
        WARNING if is_clear else NEEDS_REVIEW,
        f"{count_of(len(off), 'measurement')} "
        f"{'was' if len(off) == 1 else 'were'} not taken {planned}",
        f"The time since the measurement before was between "
        f"{_interval(min(off.values()), unit)} and {_interval(max(off.values()), unit)}."
        + (
            ""
            if tolerance is not None
            else " The methodology does not say how much the interval may differ."
        ),
        clock.column.name,
        sorted(off),
        {
            "Planned interval": planned,
            "Shortest interval in these rows": _interval(min(off.values()), unit),
            "Longest interval in these rows": _interval(max(off.values()), unit),
            "Allowed difference": allowed,
            SUGGESTION: "Check these times against the original records.",
        },
    )


def _interval(amount: float, unit: str) -> str:
    """Such as "minute" for 1, and "4 hours"."""
    amount = round(amount, 2)
    return f"1 {unit}" if amount == 1 else f"{plain_number(amount)} {unit}s"


# Experiment duration


def _experiment_duration(
    requirement: Requirement, data: CheckedData
) -> Iterator[Found]:
    wanted = requirement.interpretation or {}
    amount, unit = wanted["amount"], wanted["unit"]
    planned = _interval(amount, unit)
    clock = data.clock
    if unit == "week":  # so that a few days more or less are noticed
        amount, unit = amount * 7, "day"
    times = clock.read(unit)
    if not times:
        raise Unclear(f"{clock.column.name} has no usable times.", clock.column)
    first, last = min(times.values()), max(times.values())

    if clock.unit:
        if not clock.is_counted_from_start and first > _one(clock, unit):
            raise Unclear(
                f"{clock.column.name} does not start at 0 or 1, so it is not clear when "
                "the experiment started.",
                clock.column,
            )
        start = 0.0
        # Day 1 to day 14 can mean 14 days, or 13 days after the first.
        is_ordinal = not clock.is_counted_from_start and first == _one(clock, unit)
        options = [last, last - _one(clock, unit)] if is_ordinal else [last]
    else:
        if last == first and len(times) > 1:
            raise Unclear(
                f"All rows in {clock.column.name} have the same date, which does not show "
                "how long the experiment took.",
                clock.column,
            )
        start = first
        # From 1 March to 31 March is 30 days later, and 31 days in total.
        is_calendar = unit in ("day", "month", "year")
        options = [last - first, last - first + 1] if is_calendar else [last - first]

    found = min(options, key=lambda option: abs(option - amount))
    observed = _interval(found, unit)
    unread = len(clock.column.texts) - len(times)
    doubts = [f"{count_of(unread, 'row')} without a usable time"] if unread else []
    if abs(found - amount) < 0.5 or (found > amount and wanted["is_minimum"]):
        yield _met(
            f"The records cover {observed}, as required",
            f"The times in {clock.column.name} match the verified duration.",
            clock.column,
            observed,
            doubts,
        )
        return
    difference = _interval(abs(found - amount), unit)
    evidence = {"Recorded duration": observed, "Verified duration": planned}
    if doubts:
        evidence["Not checked"] = listing(doubts)
    if found < amount:
        yield Found(
            ERROR,
            f"The records end {difference} early",
            f"The records cover {observed}, but the methodology requires {planned}.",
            clock.column.name,
            evidence=evidence
            | {SUGGESTION: "Check whether the last records are missing."},
        )
        return
    end = start + amount + (0.5 if not clock.unit else 0)
    rows = [i for i, time in times.items() if time > end + _TINY]
    yield Found(
        ERROR,
        f"The records continue {difference} longer than planned",
        f"{row_text(data.table, rows)} {'is' if len(rows) == 1 else 'are'} after the "
        f"verified duration of {planned}.",
        clock.column.name,
        rows,
        evidence
        | {
            SUGGESTION: "Check these times. If they are correct, note the change from the "
            "methodology in the study record."
        },
    )


def _one(clock: Clock, unit: str) -> float:
    """1 in the column's own unit, given in ``unit``."""
    if clock.unit == unit:
        return 1
    seconds = {"second": 1, "minute": 60, "hour": 3600, "day": 86400, "week": 604800}
    months = {"month": 1, "year": 12}
    family = seconds if unit in seconds else months
    return family[clock.unit or unit] / family[unit]


# Units and ranges


def _plain_unit(unit: str) -> str:
    return "%" if unit.casefold() in ("percent", "per cent", "pct") else unit


def _same(first: str, second: str) -> bool:
    return equivalent(_plain_unit(first), _plain_unit(second))


def _check_units(unit: str | None, column: Column) -> None:
    """Values in different units can't be compared, and are never converted."""
    if unit and column.unit and not _same(unit, column.unit):
        raise Unclear(
            f"The methodology uses {unit}, but the name of {column.name} says "
            f"{column.unit}.",
            column,
        )


def _measurement_units(requirement: Requirement, data: CheckedData) -> Iterator[Found]:
    for wanted in (requirement.interpretation or {})["units"]:
        try:
            variables = data.find_all(wanted["variable"])
        except Unclear as problem:
            what = f" for {in_text(wanted['variable'])}"
            yield _not_checked(requirement.kind, problem, what)
            continue
        for variable in variables:
            yield _compare_unit(wanted["unit"], variable, data.columns[variable])


def _compare_unit(unit: str, variable: str, column: Column) -> Found:
    evidence = {"Unit in the column name": column.unit or "None", "Verified unit": unit}
    if column.unit is None:
        return Found(
            NEEDS_REVIEW,
            f"{variable} does not state its unit",
            f"The methodology requires {unit}, but the name of {column.name} has no unit.",
            column.name,
            evidence=evidence
            | {SUGGESTION: f"If the values are in {unit}, add it to the column name."},
        )
    if _same(column.unit, unit):
        return _met(
            f"{variable} is declared in {unit}, as required",
            "The unit in the column name matches the verified unit.",
            column,
            column.unit,
        )
    if conversion := possible_conversion(column.unit, unit):
        return Found(
            ERROR,
            f"{variable} is declared in {column.unit} instead of {unit}",
            f"The name of {column.name} says {column.unit}, but the methodology requires "
            f"{unit}. No value was converted.",
            column.name,
            evidence=evidence
            | {
                SUGGESTION: f"Convert the values ({conversion}), or correct the column "
                "name if only that is wrong."
            },
        )
    return Found(
        NEEDS_REVIEW,
        f"{variable} is declared in {column.unit}, not {unit}",
        f"The name of {column.name} says {column.unit}. No rule can tell whether that is "
        f"another way of writing {unit}.",
        column.name,
        evidence=evidence | {SUGGESTION: "Confirm which unit the values are in."},
    )


def _expected_ranges(requirement: Requirement, data: CheckedData) -> Iterator[Found]:
    for wanted in (requirement.interpretation or {})["ranges"]:
        try:
            yield _compare_range(wanted, *data.find(wanted["variable"]), data)
        except Unclear as problem:
            what = f" for {in_text(wanted['variable'])}"
            yield _not_checked(requirement.kind, problem, what)


def _compare_range(
    wanted: dict, variable: str, column: Column, data: CheckedData
) -> Found:
    if column.kind is not PreparedKind.NUMBER:
        raise Unclear(f"Most values in {column.name} are not numbers.", column)
    _check_units(wanted["unit"], column)
    low, high, unit = wanted["min"], wanted["max"], wanted["unit"]
    allowed = _range_text(low, high, unit)
    is_unit_known = bool(column.unit) or not unit
    rows = [
        i
        for i, value in enumerate(column.values)
        if value is not None
        and ((low is not None and value < low) or (high is not None and value > high))
    ]
    label = in_text(variable)
    unit_note = (
        f"The name of {column.name} does not say whether its values are in {unit}."
    )
    if not rows:
        doubts = (
            [] if is_unit_known else ["the unit, which the column name does not state"]
        )
        unread = len(column.present) - sum(v is not None for v in column.values)
        if unread:
            doubts.append(f"{count_of(unread, 'value')} that could not be read")
        return _met(
            f"All {label} values are in the verified range",
            f"Every value in {column.name} is within {allowed}. Missing values are not "
            "counted.",
            column,
            _observed_range(column),
            doubts,
        )
    values = values_text(column, rows)
    is_one = len(rows) == 1
    return Found(
        ERROR if is_unit_known else NEEDS_REVIEW,
        f"{'One' if is_one else f'{len(rows):,}'} {label} {'value is' if is_one else 'values are'} "
        "outside the verified range",
        f"{row_text(data.table, rows)} {'records' if is_one else 'record'} {values}, but "
        f"the methodology expects {allowed}."
        + ("" if is_unit_known else f" {unit_note}"),
        column.name,
        rows,
        {
            "Value" if is_one else "Values": values,
            "Verified range": allowed,
            SUGGESTION: "Compare with the original record, and check the decimal point and "
            "the unit.",
        },
    )


def _range_text(low: float | None, high: float | None, unit: str | None) -> str:
    after = "" if not unit else unit if unit == "%" else f" {unit}"
    if low is None or high is None:
        number = high if low is None else low
        return (
            f"{'at most' if low is None else 'at least'} {plain_number(number)}{after}"
        )
    return f"{plain_number(low)} to {plain_number(high)}{after}"


def _observed_range(column: Column) -> str:
    read = [i for i, value in enumerate(column.values) if value is not None]
    first, last = (f(read, key=column.values.__getitem__) for f in (min, max))
    return f"{column.texts[first]} to {column.texts[last]}"


_CHECKS: dict[
    RequirementType, Callable[[Requirement, CheckedData], Iterator[Found]]
] = {
    RequirementType.SAMPLE_SIZE: _sample_size,
    RequirementType.REQUIRED_VARIABLES: _required_variables,
    RequirementType.GROUPS_CONDITIONS: _groups_conditions,
    RequirementType.MEASUREMENT_FREQUENCY: _measurement_frequency,
    RequirementType.EXPERIMENT_DURATION: _experiment_duration,
    RequirementType.MEASUREMENT_UNITS: _measurement_units,
    RequirementType.EXPECTED_RANGES: _expected_ranges,
}
