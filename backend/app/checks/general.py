"""General Data Validation: what the data shows by itself, whatever the methodology says.

The rules are the frontend's, and are shown with every finding. ``validation/general.py``
is the same for the first endpoints, whose checks and limits differ.
"""

import re
import statistics
from collections import Counter, defaultdict
from collections.abc import Callable, Iterable, Iterator

from app.checks.table import CheckedTable, Column, Found, row_text, values_text
from app.checks.wording import count_of, in_text, listing, shown
from app.database.models import Severity
from app.dataset.display import as_text
from app.dataset.names import to_words
from app.dataset.preparation import PreparedKind, Problem
from app.dataset.reading import FORMULA_WITHOUT_RESULT
from app.dataset.values import Clue, Kind, classify
from app.validation.findings import plain_label
from app.validation.general import date_format, is_similar

ERROR, WARNING, NEEDS_REVIEW = Severity.ERROR, Severity.WARNING, Severity.NEEDS_REVIEW

RULES = {
    "missing_data": "Flags cells that are blank or hold NA, N/A, NaN or null. More than "
    "5% of a column is an error, otherwise a warning.",
    "duplicate_records": "Flags rows whose values all match an earlier row.",
    "types_formats": "Flags values written in a different type or format from the rest of "
    "the column.",
    "range_logic": "Flags values that cannot occur, such as a negative distance or an "
    "efficiency above 100%.",
    "statistical_anomalies": "Flags values more than three interquartile ranges beyond "
    "the middle half of the column. The researcher decides whether they are errors.",
    "data_consistency": "Flags labels, dates and groups that do not follow the pattern of "
    "the other rows.",
}
# Nothing is ever corrected here, so what could be done is shown with the evidence.
SUGGESTION = "Suggested correction"

_MAX_MISSING_SHARE = 0.05
_IQR_FACTOR = 3
# Below these, quartiles say little, or the numbers are probably codes.
_MIN_VALUES_FOR_OUTLIERS = 10
_MIN_DISTINCT_FOR_OUTLIERS = 5
# With more distinct values than this, a column holds free text, not labels.
_MAX_LABELS = 50


def run_check(check: str, table: CheckedTable) -> list[Found]:
    return list(_CHECKS[check](table))


# Missing data


def _missing_data(table: CheckedTable) -> Iterator[Found]:
    total = len(table.numbers)
    for column in table.columns:
        rows = [i for i, text in enumerate(column.texts) if text is None]
        if not rows:
            continue
        share = len(rows) / total
        count = count_of(len(rows), "row")
        evidence = {"Missing values": f"{len(rows):,} of {total:,} ({share:.1%})"}
        written = Counter(_how_missing(column.originals[i]) for i in rows)
        if set(written) != {"Blank"}:
            evidence["Written as"] = listing(f"{k} ({n:,})" for k, n in written.items())
        yield Found(
            ERROR if share > _MAX_MISSING_SHARE else WARNING,
            f"{column.label} is missing in {count}",
            f"{count} of {total:,} {'has' if len(rows) == 1 else 'have'} no value for "
            f"{column.name}.",
            column.name,
            rows,
            evidence
            | {
                SUGGESTION: "Add the values if the original records have them. Otherwise "
                "leave them blank, and never write 0 for an unknown value."
            },
        )


def _how_missing(value: object) -> str:
    if value is FORMULA_WITHOUT_RESULT:
        return "Excel formula without a saved result"
    text = as_text(value)
    return "Blank" if text is None else text.strip()


# Duplicate records


def _duplicate_records(table: CheckedTable) -> Iterator[Found]:
    groups: dict[tuple, list[int]] = defaultdict(list)
    columns = [[as_text(value) for value in c.originals] for c in table.columns]
    for index, row in enumerate(zip(*columns)):
        groups[row].append(index)
    repeated = [rows for rows in groups.values() if len(rows) > 1]
    if not repeated:
        return
    copies = sum(len(rows) - 1 for rows in repeated)
    same = "hold the same value in every column."
    yield Found(
        ERROR,
        "One row is repeated exactly"
        if copies == 1
        else f"{copies:,} rows are repeated exactly",
        f"{row_text(table, repeated[0])} {same}"
        if len(repeated) == 1
        else f"The rows of each of {len(repeated):,} sets {same}",
        rows=sorted(i for rows in repeated for i in rows),
        evidence={
            "Matching rows": "; ".join(
                listing(table.numbers[i] for i in rows) for rows in repeated[:10]
            )
            + (f"; {len(repeated) - 10:,} more sets" if len(repeated) > 10 else ""),
            "Extra copies": f"{copies:,}",
            SUGGESTION: "Keep one copy if the same record was entered twice. Keep all of "
            "them if they are separate measurements.",
        },
    )


# Data types and formats


def _types_formats(table: CheckedTable) -> Iterator[Found]:
    for column in table.columns:
        problems = defaultdict(list)
        for index, problem in sorted(column.problems.items()):
            problems[problem].append(index)
        if column.kind is PreparedKind.NUMBER:
            yield from _number_formats(table, column, problems)
        elif column.kind is PreparedKind.DATE:
            yield from _date_formats(table, column, problems)
        else:
            yield from _times(table, column)


def _number_formats(
    table: CheckedTable, column: Column, problems: dict[Problem, list[int]]
) -> Iterator[Found]:
    commas = problems[Problem.COMMA_NUMBER]
    if len(commas) * 2 >= len(column.present):
        yield Found(
            NEEDS_REVIEW,
            f"{column.label} is written with commas",
            f"{count_of(len(commas), 'value')} of {column.name} have a comma, which can "
            "mark decimals or thousands. They were not read as numbers, so other checks "
            "leave them out.",
            column.name,
            commas,
            {
                "Values": values_text(column, commas),
                SUGGESTION: "Save the file with decimal points and without thousands "
                "separators, and upload it as a new version.",
            },
        )
    else:
        # Only thousands are followed by exactly three digits.
        decimal = [
            i
            for i in commas
            if re.fullmatch(r"[+-]?\d*,(?!\d{3}$)\d+", _strip(column, i))
        ]
        unclear = sorted(set(commas) - set(decimal))
        if decimal:
            yield _odd_values(
                table,
                column,
                decimal,
                "uses a decimal comma",
                "use a decimal comma",
                "the other values use a decimal point",
                "Decimal point",
                "If the comma marks decimals, write "
                + listing(
                    dict.fromkeys(_strip(column, i).replace(",", ".") for i in decimal)
                )
                + ".",
            )
        if unclear:
            yield _odd_values(
                table,
                column,
                unclear,
                "has a comma with an unclear meaning",
                "have a comma with an unclear meaning",
                "the other values have no comma",
                "No comma",
                "Write the number without a thousands separator, and with a decimal point.",
            )
    if wrong := problems[Problem.NOT_A_NUMBER]:
        yield _odd_values(
            table,
            column,
            wrong,
            "is not a number",
            "are not numbers",
            "most other values are numbers",
            "Number",
            "Compare with the original record. Leave the cell blank if nothing was "
            "measured, and keep units, signs and notes in their own column.",
        )


def _date_formats(
    table: CheckedTable, column: Column, problems: dict[Problem, list[int]]
) -> Iterator[Found]:
    kinds = {i: classify(column.originals[i]) for i in column.present}
    dates = [i for i, (kind, _) in kinds.items() if kind is Kind.DATE]
    formats = {i: date_format(column.originals[i]) for i in dates}
    usual, count = Counter(formats.values()).most_common(1)[0]
    different = [i for i in dates if formats[i] != usual]
    example = shown(column.texts[next(i for i in dates if formats[i] == usual)] or "")
    if different and count * 2 > len(dates):
        yield _odd_values(
            table,
            column,
            different,
            "uses a different format",
            "use a different format",
            f"the other dates are written like {example}",
            example,
            f"Write every date like {example}, after checking which part is the day.",
        )
    elif different:
        yield Found(
            NEEDS_REVIEW,
            f"{column.label} is written in several formats",
            f"The dates in {column.name} have {len(set(formats.values()))} formats, and "
            "none of them is used for most rows.",
            column.name,
            different,
            {
                "Formats": listing(
                    column.texts[next(i for i in dates if formats[i] == name)] or ""
                    for name in dict.fromkeys(formats.values())
                ),
                SUGGESTION: "Write every date as year, month, day, such as 2026-08-04.",
            },
        )

    seen = set(different)
    day_first = [i for i in dates if kinds[i][1] is Clue.DAY_FIRST and i not in seen]
    month_first = [
        i for i in dates if kinds[i][1] is Clue.MONTH_FIRST and i not in seen
    ]
    if day_first and month_first:
        rows = sorted(day_first + month_first)
        yield _unclear_dates(
            column,
            rows,
            f"{column.label} mixes day/month and month/day",
            f"{count_of(len(day_first), 'date')} can only be day/month, and "
            f"{count_of(len(month_first), 'date')} can only be month/day.",
        )
    if unclear := [i for i in problems[Problem.AMBIGUOUS_DATE] if i not in seen]:
        yield _unclear_dates(
            column,
            unclear,
            f"{column.label} can be read as day/month or month/day",
            f"{count_of(len(unclear), 'date')} in {column.name} can be read in two ways, "
            "and no other date settles the order.",
        )
    if zones := problems[Problem.MIXED_TIME_ZONES]:
        yield _unclear_dates(
            column,
            zones,
            f"{column.label} only sometimes has a time zone",
            "Times with and without a time zone cannot be compared with each other.",
        )
    if wrong := [i for i in problems[Problem.NOT_A_DATE] if i not in seen]:
        yield _odd_values(
            table,
            column,
            wrong,
            "is not a valid date",
            "are not valid dates",
            f"most other values are dates like {example}",
            example,
            "Compare with the original record, and leave the cell blank if the date is "
            "unknown.",
        )


def _unclear_dates(
    column: Column, rows: list[int], title: str, description: str
) -> Found:
    return Found(
        NEEDS_REVIEW,
        title,
        description,
        column.name,
        rows,
        {
            "Values": values_text(column, rows),
            SUGGESTION: "Write every date as year, month, day, such as 2026-08-04, and "
            "state the time zone everywhere or nowhere.",
        },
    )


def _times(table: CheckedTable, column: Column) -> Iterator[Found]:
    kinds = {i: classify(column.originals[i])[0] for i in column.present}
    wrong = [i for i, kind in kinds.items() if kind is not Kind.TIME]
    if wrong and len(wrong) * 2 < len(kinds):
        example = (
            next(column.texts[i] for i, k in kinds.items() if k is Kind.TIME) or ""
        )
        yield _odd_values(
            table,
            column,
            wrong,
            "is not a time",
            "are not times",
            f"most other values are times like {example}",
            example,
            "Compare with the original record.",
        )


def _odd_values(
    table: CheckedTable,
    column: Column,
    rows: list[int],
    is_one: str,
    are_many: str,
    contrast: str,
    usual: str,
    suggestion: str,
) -> Found:
    is_single = len(rows) == 1
    values = values_text(column, rows)
    return Found(
        ERROR,
        f"{_how_many(column, rows)} {is_one if is_single else are_many}",
        f"{row_text(table, rows)} {'is' if is_single else 'are'} written as {values}, "
        f"while {contrast}.",
        column.name,
        rows,
        {
            _values_label(rows): values,
            "Format of the other values": usual,
            SUGGESTION: suggestion,
        },
    )


def _how_many(column: Column, rows: list[int]) -> str:
    """Such as "One grain yield value"."""
    noun = f"{in_text(column.label)} value"
    return f"One {noun}" if len(rows) == 1 else count_of(len(rows), noun)


def _values_label(rows: list[int]) -> str:
    return "Value" if len(rows) == 1 else "Values"


def _strip(column: Column, index: int) -> str:
    return (column.texts[index] or "").strip()


# Range and logic

# Quantities that can't be below zero. A name such as "depth" is left out, because
# negative depths are a common way of writing them.
_NEVER_NEGATIVE = frozenset(
    "distance length height width diameter radius thickness mass weight area volume size "
    "count concentration density age duration yield efficiency humidity salinity turbidity "
    "speed survival germination mortality viability purity biomass".split()
)
_NEVER_ABOVE_100 = frozenset(
    "efficiency survival germination mortality viability purity".split()
)
# With one of these words, a column compares values, so it may hold any number.
_COMPARES = frozenset(
    "change changes difference diff delta δ gain loss net deviation anomaly error residual "
    "log ln log2 log10 score zscore z normalized normalised standardized standardised "
    "corrected centered centred growth shift trend slope vs".split()
)
_ABSOLUTE_ZERO = {"°C": -273.15, "K": 0, "°F": -459.67}


def _range_logic(table: CheckedTable) -> Iterator[Found]:
    for column in table.columns:
        words = set(to_words(column.name))
        if column.kind is not PreparedKind.NUMBER or words & _COMPARES:
            continue
        unit = column.unit
        if words & _NEVER_NEGATIVE:
            yield from _impossible(table, column, 0, "is negative", "are negative")
        elif words & {"temperature", "temp"} and unit in _ABSOLUTE_ZERO:
            limit = "below absolute zero"
            yield from _impossible(
                table, column, _ABSOLUTE_ZERO[unit], f"is {limit}", f"are {limit}"
            )
        if words & _NEVER_ABOVE_100 and unit == "%":
            yield from _impossible(
                table, column, 100, "is above 100%", "are above 100%", is_highest=True
            )


def _impossible(
    table: CheckedTable,
    column: Column,
    limit: float,
    is_one: str,
    are_many: str,
    *,
    is_highest: bool = False,
) -> Iterator[Found]:
    rows = [
        i
        for i, value in enumerate(column.values)
        if value is not None and (value > limit if is_highest else value < limit)
    ]
    if rows:
        values = values_text(column, rows)
        side = "above" if is_highest else "below"
        yield Found(
            ERROR,
            f"{_how_many(column, rows)} {is_one if len(rows) == 1 else are_many}",
            f"{row_text(table, rows)} {'records' if len(rows) == 1 else 'record'} "
            f"{values}. {column.label} cannot be {side} {limit}{_unit_text(column)}.",
            column.name,
            rows,
            {
                _values_label(rows): values,
                f"{'Highest' if is_highest else 'Lowest'} possible value": str(limit),
                SUGGESTION: "Compare with the original record, and check the sign, the "
                "decimal point and the unit.",
            },
        )


def _unit_text(column: Column) -> str:
    if not column.unit:
        return ""
    return column.unit if column.unit == "%" else f" {column.unit}"


# Statistical anomalies


def _statistical_anomalies(table: CheckedTable) -> Iterator[Found]:
    for column in table.columns:
        if column.kind is not PreparedKind.NUMBER:
            continue
        read = {i: float(v) for i, v in enumerate(column.values) if v is not None}
        values = list(read.values())
        if (
            len(values) < _MIN_VALUES_FOR_OUTLIERS
            or len(set(values)) < _MIN_DISTINCT_FOR_OUTLIERS
        ):
            continue
        first, _, third = statistics.quantiles(values, n=4, method="inclusive")
        spread = third - first
        if spread == 0:
            continue  # half the values are equal, so every other one would count
        low, high = first - _IQR_FACTOR * spread, third + _IQR_FACTOR * spread
        rows = [i for i, value in read.items() if not low <= value <= high]
        if not rows:
            continue
        outside = set(rows)
        others = sorted((i for i in read if i not in outside), key=read.__getitem__)
        rest = (
            f"{_strip(column, others[0])} to {_strip(column, others[-1])}"
            f"{_unit_text(column)}"
        )
        written = values_text(column, rows)
        yield Found(
            NEEDS_REVIEW,
            f"{_how_many(column, rows)} {'is' if len(rows) == 1 else 'are'} far from the "
            "rest",
            f"{row_text(table, rows)} {'has' if len(rows) == 1 else 'have'} "
            f"{written}{_unit_text(column)}, while all other values are {rest}. Such "
            "values can be correct.",
            column.name,
            rows,
            {
                _values_label(rows): written,
                "All other values": rest,
                "Limits used": f"{low:.4g} to {high:.4g}",
                SUGGESTION: "Compare with the original record. Keep the value if it was "
                "measured correctly.",
            },
        )


# Consistency


def _data_consistency(table: CheckedTable) -> Iterator[Found]:
    for column in table.columns:
        if column.kind is PreparedKind.AS_WRITTEN:
            yield from _labels(table, column)
    for column in table.columns:
        if column.kind is PreparedKind.DATE:
            yield from _group_with_other_date(table, column)


def _labels(table: CheckedTable, column: Column) -> Iterator[Found]:
    """Labels that are probably meant to be the same."""
    spellings: dict[str, Counter[str]] = defaultdict(Counter)
    rows: dict[str, list[int]] = defaultdict(list)
    for index in column.present:
        text = column.texts[index] or ""
        spellings[plain_label(text)][text] += 1
        rows[plain_label(text)].append(index)

    varied = {key: found for key, found in spellings.items() if len(found) > 1}
    if varied:
        usual = {key: found.most_common(1)[0][0] for key, found in varied.items()}
        unusual = sorted(
            i for key in varied for i in rows[key] if column.texts[i] != usual[key]
        )
        many = [listing(found, 4) for found in list(varied.values())[:10]]
        yield Found(
            WARNING,
            f"{column.label} is written as {listing(_most_used(varied), 4)}"
            if len(varied) == 1
            else f"{len(varied):,} {in_text(column.label)} labels are written in more "
            "than one way",
            f"{row_text(table, unusual)} {'uses' if len(unusual) == 1 else 'use'} other "
            "capitals or spaces, so grouping by "
            f"{column.name} would treat the same label as different ones.",
            column.name,
            unusual,
            {
                "Spellings": "; ".join(many),
                SUGGESTION: f"Write {listing(usual.values())} everywhere.",
            },
        )
    if len(spellings) > _MAX_LABELS:
        return
    # The more common label is probably the intended one.
    keys = sorted(spellings, key=lambda key: -len(rows[key]))
    for position, usual_key in enumerate(keys):
        for key in keys[position + 1 :]:
            if is_similar(usual_key, key):
                first, second = (
                    shown(spellings[k].most_common(1)[0][0]) for k in (usual_key, key)
                )
                yield Found(
                    NEEDS_REVIEW,
                    f"{column.label} has two similar labels, {first} and {second}",
                    f"{first} is in {count_of(len(rows[usual_key]), 'row')} and {second} "
                    f"is in {count_of(len(rows[key]), 'row')}. One may be a misspelling.",
                    column.name,
                    rows[key],
                    {
                        "Labels": f"{first} and {second}",
                        SUGGESTION: f"Write {first} if both mean the same.",
                    },
                )


def _most_used(varied: dict[str, Counter[str]]) -> Iterable[str]:
    [found] = varied.values()
    return (text for text, _ in found.most_common())


def _group_with_other_date(table: CheckedTable, dates: Column) -> Iterator[Found]:
    """One group whose rows all have a date that no other group has."""
    read = {i: value for i, value in enumerate(dates.values) if value is not None}
    if len(set(read.values())) != 2:
        return
    for column in table.columns:
        if column is dates or column.kind is PreparedKind.DATE:
            continue
        groups: dict[str, list[int]] = defaultdict(list)
        for index in read:
            if text := column.texts[index]:
                groups[plain_label(text)].append(index)
        if not 3 <= len(groups) <= _MAX_LABELS or min(map(len, groups.values())) < 2:
            continue
        dates_of = {key: {read[i] for i in rows} for key, rows in groups.items()}
        if any(len(found) > 1 for found in dates_of.values()):
            continue
        by_date: dict[object, list[str]] = defaultdict(list)
        for key, [date] in dates_of.items():
            by_date[date].append(key)
        alone = [keys[0] for keys in by_date.values() if len(keys) == 1]
        if len(alone) != 1:
            continue
        rows = groups[alone[0]]
        others = next(i for i in read if read[i] != read[rows[0]])
        own, usual = _strip(dates, rows[0]), _strip(dates, others)
        group = f"{column.label} {_strip(column, rows[0])}"
        direction = "later" if read[rows[0]] > read[others] else "earlier"
        yield Found(
            WARNING,
            f"{group} has {'a' if direction == 'later' else 'an'} {direction} "
            f"{in_text(dates.label)} than the rest",
            f"All {len(rows):,} rows of {in_text(group)} are dated {own}. All other rows "
            f"are dated {usual}.",
            dates.name,
            rows,
            {
                group: own,
                "All other rows": usual,
                SUGGESTION: "Confirm that this group was handled on another date.",
            },
        )
        return  # other columns would only describe the same rows


_CHECKS: dict[str, Callable[[CheckedTable], Iterator[Found]]] = {
    "missing_data": _missing_data,
    "duplicate_records": _duplicate_records,
    "types_formats": _types_formats,
    "range_logic": _range_logic,
    "statistical_anomalies": _statistical_anomalies,
    "data_consistency": _data_consistency,
}
GENERAL_CHECKS = tuple(_CHECKS)
