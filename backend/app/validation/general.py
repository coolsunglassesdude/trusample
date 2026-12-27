"""General data-quality checks, which apply whatever the methodology says.

Severities: an error breaks a clear rule, a warning needs the researcher's review,
and information is context. No value is ever called wrong without a rule.
"""

import re
import statistics
from collections import Counter, defaultdict
from collections.abc import Iterator
from difflib import SequenceMatcher
from typing import Any

from app.database.models import ColumnRole, Severity, SourceEngine
from app.dataset.inspection import split_unit
from app.dataset.matching import same_unit
from app.dataset.preparation import (
    ChangeCode,
    PreparedColumn,
    PreparedKind,
    Problem,
    WorkingCopy,
)
from app.dataset.values import Clue, Kind, classify
from app.validation.findings import (
    CheckResult,
    Finding,
    affected,
    plain_label,
)

ERROR, WARNING, INFORMATION = Severity.ERROR, Severity.WARNING, Severity.INFORMATION

_IQR_FACTOR = 1.5
# Below these, quartiles say little, or the numbers are probably codes.
_MIN_VALUES_FOR_OUTLIERS = 10
_MIN_DISTINCT_FOR_OUTLIERS = 5
# With more distinct values than this, a column holds free text, not labels.
_MAX_LABELS = 50
_SIMILAR_LABELS = 0.85
_MIN_SIMILAR_LENGTH = 5
_MISSING_CODES = {
    "na", "n/a", "n.a.", "nan", "null", "none", "missing", "-", "--", ".", "?", "nd",
    "n.d.", "not available", "not recorded", "#n/a",
}  # fmt: skip


def run_general_checks(copy: WorkingCopy) -> tuple[list[Finding], list[CheckResult]]:
    findings = [
        *_missing_data(copy),
        *_duplicates(copy),
        *_types_and_formats(copy),
        *_consistency(copy),
    ]
    results = [
        _result(name)
        for name in ("missing_data", "duplicates", "types_and_formats", "consistency")
    ]
    numeric = [
        column
        for column in copy.columns
        if column.role is ColumnRole.VARIABLE and column.kind is PreparedKind.NUMBER
    ]
    suitable = [column for column in numeric if _suits_outlier_check(column)]
    for column in suitable:
        findings += _outliers(copy, column)
    reason = None
    if not numeric:
        reason = "No column is confirmed as a numeric variable."
    elif not suitable:
        reason = "The numeric variables have too few or too similar values."
    results.append(_result("statistical_anomalies", reason))
    return findings, results


def _result(check: str, reason: str | None = None) -> CheckResult:
    return CheckResult(SourceEngine.GENERAL, check, reason)


def _finding(check: str, issue_type: str, severity: Severity, **fields) -> Finding:
    return Finding(
        issue_type=issue_type,
        severity=severity,
        engine=SourceEngine.GENERAL,
        check=check,
        **fields,
    )


def _changed_rows(copy: WorkingCopy, code: ChangeCode) -> list[int]:
    return [
        row for change in copy.changes if change.code is code for row in change.rows
    ]


# Missing data


def _missing_data(copy: WorkingCopy) -> Iterator[Finding]:
    check = "missing_data"
    if not copy.row_numbers:
        yield _finding(
            check,
            "no_data_rows",
            ERROR,
            description="The table has no rows of data.",
            detection_method="Counted the rows that contain at least one value.",
            rule="A dataset needs at least one row of data.",
        )
        return
    if rows := _changed_rows(copy, ChangeCode.BLANK_ROWS_SKIPPED):
        yield _finding(
            check,
            "empty_rows",
            INFORMATION,
            description="There are empty rows between rows of data.",
            detection_method="Looked for rows without any value.",
            rule="Empty rows can hide records that were not entered.",
            rows=rows,
        )
    if rows := _changed_rows(copy, ChangeCode.SHORT_ROWS_FILLED):
        yield _finding(
            check,
            "short_rows",
            WARNING,
            description="Some rows have fewer values than the header has columns.",
            detection_method="Compared the number of values in each row with the header.",
            rule="Every row should have a value or an empty cell for each column.",
            rows=rows,
        )

    for column in copy.columns:
        blank = [
            i
            for i, value in enumerate(column.values)
            if value is None and i not in column.problems
        ]
        if not blank:
            continue
        severity, rule = _missing_severity(column)
        is_empty = len(blank) == len(column.values)
        yield _finding(
            check,
            "empty_column" if is_empty else "missing_values",
            severity,
            description=(
                "The column has no values."
                if is_empty
                else f"{len(blank)} of {len(column.values)} values are blank."
            ),
            detection_method="Looked for blank cells.",
            rule=rule,
            evidence={"blank": len(blank), "total": len(column.values)},
            column=column,
            rows=[copy.row_numbers[i] for i in blank],
        )


def _missing_severity(column: PreparedColumn) -> tuple[Severity, str]:
    if column.role is ColumnRole.SAMPLE_ID:
        return ERROR, "Every record needs the ID of the sample it belongs to."
    if column.role in (ColumnRole.VARIABLE, ColumnRole.GROUP, ColumnRole.TIMESTAMP):
        return WARNING, (
            "The column is confirmed as part of the study. Whether a blank matters "
            "depends on the study design."
        )
    return INFORMATION, "The column's meaning is not confirmed, so blanks may be fine."


# Duplicates


def _duplicates(copy: WorkingCopy) -> Iterator[Finding]:
    check = "duplicates"
    ids = _column(copy, ColumnRole.SAMPLE_ID)
    times = _column(copy, ColumnRole.TIMESTAMP)

    same_rows = defaultdict(list)
    for i in range(len(copy.row_numbers)):
        same_rows[tuple(column.originals[i] for column in copy.columns)].append(i)
    repeats = [indexes for indexes in same_rows.values() if len(indexes) > 1]
    if repeats:
        yield _finding(
            check,
            "duplicate_rows",
            # Without an ID, equal rows may simply be equal measurements.
            WARNING if ids else INFORMATION,
            description=(
                "Some rows are identical in every column that is not ignored."
                + ("" if ids else " No sample ID is confirmed, so they may be valid.")
            ),
            detection_method="Compared whole rows exactly as written.",
            rule="A record should normally appear only once.",
            rows=sorted(copy.row_numbers[i] for indexes in repeats for i in indexes),
            evidence=_row_groups(copy, repeats),
        )
    if ids is None:
        return

    # Rows already reported as identical are counted once here.
    distinct = sorted(indexes[0] for indexes in same_rows.values())
    has_times = times is not None and times.kind is PreparedKind.DATE
    same_ids = defaultdict(list)
    for i in distinct:
        if ids.values[i] is None or (has_times and times.values[i] is None):
            continue
        same_ids[
            plain_label(ids.values[i]), times.values[i] if has_times else None
        ].append(i)
    repeats = [indexes for indexes in same_ids.values() if len(indexes) > 1]
    if not repeats:
        return
    rows = sorted(i for indexes in repeats for i in indexes)
    if has_times:
        yield _finding(
            check,
            "repeated_id_and_time",
            WARNING,
            description=(
                "Some samples have several different records for the same time. They "
                "may be valid repeats or conflicting entries."
            ),
            detection_method="Compared the sample ID and time of every record.",
            rule="A sample normally has one record for each time.",
            evidence=_row_groups(copy, repeats),
            **affected(copy, ids, rows),
        )
    else:
        yield _finding(
            check,
            "repeated_ids",
            INFORMATION,
            description=(
                "Some sample IDs appear in several records. They may be repeated "
                "measurements; no column with usable times is confirmed to tell."
            ),
            detection_method="Counted the records of every sample ID.",
            rule="Repeated IDs are only a problem if each sample was measured once.",
            evidence=_row_groups(copy, repeats),
            **affected(copy, ids, rows),
        )


def _row_groups(copy: WorkingCopy, groups: list[list[int]]) -> dict[str, Any]:
    return {
        "group_count": len(groups),
        "first_groups": [[copy.row_numbers[i] for i in g[:20]] for g in groups[:20]],
    }


def _column(copy: WorkingCopy, role: ColumnRole) -> PreparedColumn | None:
    return next((column for column in copy.columns if column.role is role), None)


# Data types and formats


_PROBLEMS = {
    Problem.NOT_A_NUMBER: (
        "invalid_number", ERROR, "Some values are not numbers.",
        "The column is confirmed as a variable and most of its values are numbers.",
    ),
    Problem.COMMA_NUMBER: (
        "unclear_number", WARNING,
        "Some numbers contain a comma, which could mark decimals or thousands.",
        "A number must have only one possible meaning.",
    ),
    Problem.NOT_A_DATE: (
        "invalid_date", ERROR, "Some values are not valid dates.",
        "The column is confirmed, and holds dates.",
    ),
    Problem.AMBIGUOUS_DATE: (
        "ambiguous_date", WARNING,
        "Some dates could be read as day/month or month/day.",
        "A date must have only one possible meaning.",
    ),
    Problem.MIXED_TIME_ZONES: (
        "mixed_time_zones", WARNING,
        "Only some of the times state a time zone, so they cannot be compared.",
        "Either all times or none should state a time zone.",
    ),
    Problem.FORMULA_WITHOUT_RESULT: (
        "formula_without_result", WARNING,
        "Some Excel formulas have no saved result, so their values are unknown.",
        "Every formula needs a saved result to be checked.",
    ),
}  # fmt: skip


def _types_and_formats(copy: WorkingCopy) -> Iterator[Finding]:
    for column in copy.columns:
        yield from _problems(copy, column)
        kinds = {
            i: classify(value)
            for i, value in enumerate(column.originals)
            # Neither blank nor an unknown formula result.
            if (column.values[i] is not None or i in column.problems)
            and column.problems.get(i) is not Problem.FORMULA_WITHOUT_RESULT
        }
        if kinds:
            yield from _unexpected_kinds(copy, column, kinds)
            yield from _date_formats(copy, column, kinds)


def _problems(copy: WorkingCopy, column: PreparedColumn) -> Iterator[Finding]:
    grouped = defaultdict(list)
    for index in sorted(column.problems):
        problem = column.problems[index]
        is_code = (
            problem in (Problem.NOT_A_NUMBER, Problem.NOT_A_DATE)
            and plain_label(column.originals[index]) in _MISSING_CODES
        )
        grouped[None if is_code else problem].append(index)
    method = "Tried to read each value as the column's confirmed kind."
    for problem, indexes in grouped.items():
        issue_type, severity, description, rule = (
            _PROBLEMS[problem]
            if problem
            else (
                "missing_value_code", WARNING,
                "Some values look like codes for missing data. They were not treated "
                "as blank.",
                "Confirm what these codes mean.",
            )
        )  # fmt: skip
        yield _finding(
            "types_and_formats",
            issue_type,
            severity,
            description=description,
            detection_method=method,
            rule=rule,
            **affected(copy, column, indexes),
        )


def _unexpected_kinds(
    copy: WorkingCopy,
    column: PreparedColumn,
    kinds: dict[int, tuple[Kind, Clue | None]],
) -> Iterator[Finding]:
    check = "types_and_formats"
    method = "Looked at what kind of value each cell holds."
    if column.role is ColumnRole.TIMESTAMP and column.kind is not PreparedKind.DATE:
        yield _finding(
            check,
            "times_not_dates",
            WARNING,
            description=(
                "The confirmed time column holds no dates. Labels such as 'Day 1' do "
                "not show the exact time between measurements."
            ),
            detection_method=method,
            rule="The column is confirmed as the time of each record.",
            **affected(copy, column, kinds),
        )
    elif (
        column.role is ColumnRole.VARIABLE
        and column.unit
        and column.kind is not PreparedKind.NUMBER
    ):
        yield _finding(
            check,
            "variable_not_numeric",
            WARNING,
            description="The variable has a unit, but most of its values are not numbers.",
            detection_method=method,
            rule="A variable measured in a unit should hold numbers.",
            evidence={"unit": column.unit},
            **affected(
                copy, column, [i for i, k in kinds.items() if k[0] != Kind.NUMBER]
            ),
        )
    elif column.role is None:
        counts = Counter(kind for kind, _ in kinds.values())
        kind, count = counts.most_common(1)[0]
        if kind in (Kind.NUMBER, Kind.DATE) and len(kinds) > count > len(kinds) / 2:
            yield _finding(
                check,
                "mixed_types",
                WARNING,
                description=f"Most values are a {kind.value}, but some are not.",
                detection_method=method,
                rule="A column should normally hold one kind of value. This column's "
                "meaning is not confirmed.",
                evidence={"counts": {k.value: n for k, n in counts.items()}},
                **affected(copy, column, [i for i, k in kinds.items() if k[0] != kind]),
            )


def _date_formats(
    copy: WorkingCopy,
    column: PreparedColumn,
    kinds: dict[int, tuple[Kind, Clue | None]],
) -> Iterator[Finding]:
    dates = {i: clue for i, (kind, clue) in kinds.items() if kind is Kind.DATE}
    if len(dates) * 2 <= len(kinds):
        return
    check = "types_and_formats"
    day_first = [i for i, clue in dates.items() if clue is Clue.DAY_FIRST]
    month_first = [i for i, clue in dates.items() if clue is Clue.MONTH_FIRST]
    if day_first and month_first:
        yield _finding(
            check,
            "mixed_date_order",
            WARNING,
            description="Some dates put the day first and others the month.",
            detection_method="Compared dates that can only be read one way.",
            rule="All dates in a column should use the same order.",
            evidence={"day_first": len(day_first), "month_first": len(month_first)},
            **affected(copy, column, min(day_first, month_first, key=len)),
        )
    formats = {i: _date_format(column.originals[i]) for i in dates}
    counts = Counter(formats.values())
    if len(counts) > 1:
        usual = counts.most_common(1)[0][0]
        yield _finding(
            check,
            "inconsistent_date_format",
            INFORMATION,
            description="The dates are written in different formats.",
            detection_method="Compared how each date is written.",
            rule="One format per column avoids misreading.",
            evidence={"formats": dict(counts.most_common(20))},
            **affected(copy, column, [i for i, f in formats.items() if f != usual]),
        )


def _date_format(value: Any) -> str:
    if not isinstance(value, str):
        return "Excel date"
    text = re.sub(r"[A-Za-z]{3,}", "Month", value.strip())
    text = re.sub(r"\d{1,2}:\d{2}.*", "time", text)
    text = re.sub(r"\d{4}", "YYYY", text)
    return re.sub(r"\d{1,2}", "00", text)


# Statistical anomalies


def _suits_outlier_check(column: PreparedColumn) -> bool:
    values = [value for value in column.values if value is not None]
    return (
        len(values) >= _MIN_VALUES_FOR_OUTLIERS
        and len(set(values)) >= _MIN_DISTINCT_FOR_OUTLIERS
    )


def _outliers(copy: WorkingCopy, column: PreparedColumn) -> Iterator[Finding]:
    values = [float(value) for value in column.values if value is not None]
    first, _, third = statistics.quantiles(values, n=4, method="inclusive")
    spread = third - first
    if spread == 0:
        return  # more than half the values are equal, so every other one would count
    lower, upper = first - _IQR_FACTOR * spread, third + _IQR_FACTOR * spread
    outside = [
        i
        for i, value in enumerate(column.values)
        if value is not None and not lower <= value <= upper
    ]
    if outside:
        yield _finding(
            "statistical_anomalies",
            "statistical_outlier",
            WARNING,
            description=(
                "Some values are far from the others. This is a reason to review them, "
                "not proof that they are wrong."
            ),
            detection_method=(
                f"Interquartile range: more than {_IQR_FACTOR} times the range outside "
                "the middle half of the column's values."
            ),
            rule="A screening method. No limit was set by the researcher.",
            evidence={
                "first_quartile": first,
                "third_quartile": third,
                "lower_limit": lower,
                "upper_limit": upper,
                "values_compared": len(values),
            },
            **affected(copy, column, outside),
        )


# Consistency


def _consistency(copy: WorkingCopy) -> Iterator[Finding]:
    for column in copy.columns:
        name_unit = split_unit(column.name)[1]
        if column.unit and name_unit and not same_unit(name_unit, column.unit):
            yield _finding(
                "consistency",
                "conflicting_units",
                WARNING,
                description="The column name and the confirmed unit differ.",
                detection_method="Compared the unit in the name with the confirmed one.",
                rule="A column should have one unit.",
                evidence={"unit_in_name": name_unit, "confirmed_unit": column.unit},
                column=column,
            )
        if column.kind is PreparedKind.AS_WRITTEN:
            yield from _labels(copy, column)


def _labels(copy: WorkingCopy, column: PreparedColumn) -> Iterator[Finding]:
    """Find labels that are probably meant to be the same."""
    spellings: dict[str, Counter[str]] = defaultdict(Counter)
    indexes: dict[str, list[int]] = defaultdict(list)
    for i, value in enumerate(column.originals):
        if isinstance(value, str) and column.values[i] is not None:
            key = plain_label(value)
            spellings[key][value] += 1
            indexes[key].append(i)
    is_id = column.role is ColumnRole.SAMPLE_ID
    if len(spellings) > _MAX_LABELS and not is_id:
        return
    is_key = is_id or column.role is ColumnRole.GROUP

    varied = {key: found for key, found in spellings.items() if len(found) > 1}
    if varied:
        unusual = sorted(
            i
            for key, found in varied.items()
            for i in indexes[key]
            if column.originals[i] != found.most_common(1)[0][0]
        )
        yield _finding(
            "consistency",
            "inconsistent_labels",
            WARNING if is_key else INFORMATION,
            description="The same label is written in different ways.",
            detection_method="Compared labels while ignoring capitals and extra spaces.",
            rule="One label should be written one way. Nothing was changed.",
            evidence={
                "variants": [
                    dict(f.most_common(20)) for f in list(varied.values())[:20]
                ]
            },
            **affected(copy, column, unusual),
        )

    if is_id:  # neighbouring IDs are similar by design
        return
    keys = sorted(spellings, key=lambda key: -len(indexes[key]))
    for position, usual in enumerate(keys):
        similar = [k for k in keys[position + 1 :] if _is_similar(usual, k)]
        for key in similar:
            yield _finding(
                "consistency",
                "similar_labels",
                WARNING if is_key else INFORMATION,
                description="Two labels are so similar that one may be misspelled.",
                detection_method="Compared the spelling of the column's labels.",
                rule="Confirm whether these are different. Nothing was changed.",
                evidence={
                    "labels": [
                        spellings[k].most_common(1)[0][0][:255] for k in (usual, key)
                    ]
                },
                **affected(copy, column, indexes[key]),
            )


def _is_similar(first: str, second: str) -> bool:
    if (
        min(len(first), len(second)) < _MIN_SIMILAR_LENGTH
        or max(len(first), len(second)) > 100
    ):
        return False
    if re.findall(r"\d+", first) != re.findall(r"\d+", second):
        return False  # "Group 1" and "Group 2" are different things
    # "treated" and "untreated" are opposites, not misspellings.
    if first.endswith(second) or second.endswith(first):
        return False
    return (
        SequenceMatcher(None, first, second, autojunk=False).ratio() >= _SIMILAR_LABELS
    )
