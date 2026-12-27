"""Compares a dataset with the researcher's verified methodology.

Only verified requirements and confirmed columns are used. If something needed is
missing or unclear, the requirement is reported as not checked instead of failed.
"""

import datetime as dt
from collections import defaultdict
from collections.abc import Iterator, Sequence

from app.database.models import (
    ColumnRole,
    MethodologyRequirement,
    RequirementKind,
    Severity,
    SourceEngine,
)
from app.dataset.mapping import MappingView
from app.dataset.matching import same_unit
from app.dataset.preparation import PreparedColumn, PreparedKind, WorkingCopy
from app.validation.findings import (
    CheckResult,
    Finding,
    affected,
    examples,
    plain_label,
)
from app.validation.schedule import (
    DAY,
    describe,
    in_whole_days,
    is_shorter_than_a_day,
    later,
    month_end_leeway,
)
from app.validation.units import equivalent, possible_conversion

ERROR, WARNING, INFORMATION = Severity.ERROR, Severity.WARNING, Severity.INFORMATION

_CHECKS = {
    RequirementKind.SAMPLE_SIZE: "sample_size",
    RequirementKind.VARIABLE: "required_variables_and_units",
    RequirementKind.GROUP: "groups",
    RequirementKind.MEASUREMENT_INTERVAL: "measurement_frequency",
    RequirementKind.DURATION: "experiment_duration",
    RequirementKind.EXPECTED_RANGE: "expected_ranges",
}


def run_methodology_checks(
    copy: WorkingCopy,
    mapping: MappingView,
    requirements: Sequence[MethodologyRequirement] | None,
) -> tuple[list[Finding], list[CheckResult]]:
    """Pass None as the requirements if the experiment has no active methodology."""
    if requirements is None:
        reason = "The experiment has no active methodology."
        return [], [_result(check, reason) for check in _CHECKS.values()]
    checker = _Checker(copy, mapping, requirements)
    findings: list[Finding] = []
    results = []
    for kind, check in _CHECKS.items():
        items = checker.by_kind[kind]
        if not items:
            results.append(_result(check, "The methodology has no such requirement."))
            continue
        if not copy.row_numbers and kind is not RequirementKind.VARIABLE:
            results.append(_result(check, "The table has no rows of data."))
            continue
        for item in items:
            findings += checker.check(item)
        if kind is RequirementKind.GROUP:
            findings += checker.unrecognised_groups()
        elif kind is RequirementKind.SAMPLE_SIZE:
            findings += checker.conflicting_sizes()
        results.append(_result(check))
    return findings, results


def _result(check: str, reason: str | None = None) -> CheckResult:
    return CheckResult(SourceEngine.METHODOLOGY, check, reason)


def _finding(
    requirement: MethodologyRequirement, issue_type: str, severity: Severity, **fields
) -> Finding:
    return Finding(
        issue_type=issue_type,
        severity=severity,
        engine=SourceEngine.METHODOLOGY,
        check=_CHECKS[requirement.kind],
        requirement_id=requirement.id,
        **fields,
    )


class _Checker:
    def __init__(
        self,
        copy: WorkingCopy,
        mapping: MappingView,
        requirements: Sequence[MethodologyRequirement],
    ):
        self.by_kind: dict[RequirementKind, list[MethodologyRequirement]] = {
            kind: [r for r in requirements if r.kind is kind]
            for kind in RequirementKind
        }
        self._copy = copy
        # Columns whose decision is outdated have no role in the working copy.
        self._roles = {c.role: c for c in copy.columns if c.role}
        self._variables = {
            plain_label(c.variable): c for c in copy.columns if c.variable
        }
        self._all_columns_confirmed = all(
            column.mapping and not column.needs_confirmation
            for column in mapping.columns
        )
        self._units = {
            plain_label(r.value["name"]): r.value["unit"]
            for r in self.by_kind[RequirementKind.VARIABLE]
        }

    def check(self, item: MethodologyRequirement) -> Iterator[Finding]:
        checks = {
            RequirementKind.SAMPLE_SIZE: self._sample_size,
            RequirementKind.VARIABLE: self._variable,
            RequirementKind.GROUP: self._group,
            RequirementKind.MEASUREMENT_INTERVAL: self._interval,
            RequirementKind.DURATION: self._duration,
            RequirementKind.EXPECTED_RANGE: self._range,
        }
        return checks[item.kind](item)

    def _not_checked(
        self,
        item: MethodologyRequirement,
        reason: str,
        column: PreparedColumn | None = None,
        **evidence,
    ) -> Finding:
        return _finding(
            item,
            "requirement_not_checked",
            WARNING,
            description=f"This requirement could not be checked. {reason}",
            detection_method="Looked for the confirmed columns that the check needs.",
            rule="Unclear information is reported instead of being guessed.",
            column=column,
            evidence={"requirement": item.value, **evidence},
        )

    # Sample size

    def _sample_size(self, item: MethodologyRequirement) -> Iterator[Finding]:
        ids = self._roles.get(ColumnRole.SAMPLE_ID)
        if ids is None:
            yield self._not_checked(item, "No column is confirmed as the sample ID.")
            return
        rows = range(len(self._copy.row_numbers))
        group = item.value["group"]
        unknown_group = 0
        if group:
            groups = self._roles.get(ColumnRole.GROUP)
            if groups is None:
                yield self._not_checked(item, "No column is confirmed as the group.")
                return
            unknown_group = sum(value is None for value in groups.values)
            rows = [
                i
                for i in rows
                if groups.values[i] is not None
                and plain_label(groups.values[i]) == plain_label(group)
            ]
            if not rows:
                yield self._not_checked(
                    item, "The group's name does not appear in the data.", groups
                )
                return
        found = {str(ids.values[i]).strip() for i in rows if ids.values[i] is not None}
        expected = item.value["count"]
        if len(found) == expected:
            return
        unclear = {
            "rows_without_id": sum(ids.values[i] is None for i in rows),
            "rows_without_group": unknown_group,
            "ids_that_differ_only_in_capitals_or_spaces": len(found)
            - len({plain_label(value) for value in found}),
        }
        is_certain = len(found) < expected and not any(unclear.values())
        yield _finding(
            item,
            "sample_size_mismatch",
            ERROR if is_certain else WARNING,
            description=(
                f"The data has {len(found)} different samples"
                f"{f' in the group {group!r}' if group else ''}, but the methodology "
                f"states {expected}."
                + (
                    " Some IDs or groups are unclear, so the count may be wrong."
                    if any(unclear.values())
                    else ""
                )
            ),
            detection_method="Counted the different sample IDs, not the rows.",
            rule=f"The verified sample size is {expected}.",
            column=ids,
            evidence={"expected": expected, "found": len(found), **unclear},
        )

    def conflicting_sizes(self) -> Iterator[Finding]:
        sizes = self.by_kind[RequirementKind.SAMPLE_SIZE]
        total = next((s for s in sizes if s.value["group"] is None), None)
        by_group = {
            plain_label(s.value["group"]): s.value["count"]
            for s in sizes
            if s.value["group"]
        }
        groups = {
            plain_label(g.value["name"]) for g in self.by_kind[RequirementKind.GROUP]
        }
        if total and groups and groups == set(by_group):
            if sum(by_group.values()) != total.value["count"]:
                yield _finding(
                    total,
                    "conflicting_requirements",
                    WARNING,
                    description=(
                        "The sample sizes of the groups do not add up to the total "
                        "sample size in the methodology."
                    ),
                    detection_method="Added the verified sample sizes of all groups.",
                    rule="The methodology should not contradict itself.",
                    evidence={
                        "total": total.value["count"],
                        "sum_of_groups": sum(by_group.values()),
                    },
                )

    # Variables and units

    def _variable(self, item: MethodologyRequirement) -> Iterator[Finding]:
        name, unit = item.value["name"], item.value["unit"]
        column = self._variables.get(plain_label(name))
        if column is None:
            if not item.value["required"]:
                return
            is_certain = self._all_columns_confirmed
            yield _finding(
                item,
                "required_variable_missing"
                if is_certain
                else "required_variable_not_confirmed",
                ERROR if is_certain else WARNING,
                description=(
                    f"No column holds the required variable {name!r}."
                    if is_certain
                    else f"No column is confirmed as the required variable {name!r}. "
                    "Some columns still need to be confirmed."
                ),
                detection_method="Looked for the variable in the confirmed columns.",
                rule=f"The verified methodology requires {name!r}.",
                evidence={"requirement": item.value},
            )
            return
        if unit is None or same_unit(unit, column.unit):
            return
        evidence = {"expected_unit": unit, "column_unit": column.unit}
        if column.unit is None:
            issue_type, severity = "unit_not_stated", WARNING
            description = "The column's unit is not stated."
        elif equivalent(unit, column.unit):
            issue_type, severity = "unit_written_differently", INFORMATION
            description = "The unit is the same, but written differently."
        else:
            issue_type, severity = "unit_mismatch", ERROR
            description = (
                f"The column is in {column.unit!r}, but the methodology states {unit!r}. "
                "No values were converted."
            )
            evidence["possible_conversion"] = possible_conversion(column.unit, unit)
        yield _finding(
            item,
            issue_type,
            severity,
            description=description,
            detection_method="Compared the confirmed unit with the methodology's.",
            rule=f"The verified unit of {name!r} is {unit!r}.",
            column=column,
            evidence=evidence,
        )

    # Groups

    def _group(self, item: MethodologyRequirement) -> Iterator[Finding]:
        name = item.value["name"]
        groups = self._roles.get(ColumnRole.GROUP)
        if groups is None:
            yield self._not_checked(item, "No column is confirmed as the group.")
            return
        labels = {plain_label(value) for value in groups.values if value is not None}
        if plain_label(name) in labels:
            return
        unrecognised = sorted(labels - self._expected_groups())
        yield _finding(
            item,
            "expected_group_missing",
            WARNING if unrecognised else ERROR,
            description=(
                f"The expected group {name!r} does not appear in the data."
                + (
                    " It may be written differently: some labels are not recognised."
                    if unrecognised
                    else ""
                )
            ),
            detection_method="Compared group labels, ignoring capitals and spaces.",
            rule=f"The verified methodology includes the group {name!r}.",
            column=groups,
            evidence={"unrecognised_labels": [x[:255] for x in unrecognised[:20]]},
        )

    def unrecognised_groups(self) -> Iterator[Finding]:
        groups = self._roles.get(ColumnRole.GROUP)
        if groups is None:
            return
        expected = self._expected_groups()
        rows = [
            i
            for i, value in enumerate(groups.values)
            if value is not None and plain_label(value) not in expected
        ]
        if rows:
            yield Finding(
                issue_type="unrecognised_group",
                severity=WARNING,
                engine=SourceEngine.METHODOLOGY,
                check=_CHECKS[RequirementKind.GROUP],
                description="Some group labels are not in the methodology.",
                detection_method="Compared group labels, ignoring capitals and spaces.",
                rule="Groups should be those of the verified methodology.",
                evidence={
                    "expected_groups": [
                        g.value["name"] for g in self.by_kind[RequirementKind.GROUP]
                    ]
                },
                **affected(self._copy, groups, rows),
            )

    def _expected_groups(self) -> set[str]:
        return {
            plain_label(g.value["name"]) for g in self.by_kind[RequirementKind.GROUP]
        }

    # Measurement frequency

    def _interval(self, item: MethodologyRequirement) -> Iterator[Finding]:
        name = item.value["variable"]
        measured = None
        if name:
            measured = self._variables.get(plain_label(name))
            if measured is None:
                yield self._not_checked(
                    item, f"No column is confirmed as the variable {name!r}."
                )
                return
        ids, times = (
            self._roles.get(role)
            for role in (ColumnRole.SAMPLE_ID, ColumnRole.TIMESTAMP)
        )
        if ids is None or times is None:
            yield self._not_checked(
                item, "The sample ID and time columns must both be confirmed."
            )
            return
        if times.kind is not PreparedKind.DATE:
            yield self._not_checked(item, "The time column holds no dates.", times)
            return
        if measured is not None:
            yield from self._gaps(item, ids, times, [measured])
            return
        # The default interval, for variables that have none of their own.
        own = {
            plain_label(r.value["variable"])
            for r in self.by_kind[RequirementKind.MEASUREMENT_INTERVAL]
            if r.value["variable"]
        }
        others = [c for name, c in self._variables.items() if name not in own]
        if others:
            for column in others:
                yield from self._gaps(item, ids, times, [column])
        elif not own:
            yield from self._gaps(item, ids, times, [])

    def _gaps(
        self,
        item: MethodologyRequirement,
        ids: PreparedColumn,
        times: PreparedColumn,
        measured: list[PreparedColumn],
    ) -> Iterator[Finding]:
        every, unit = item.value["every"], item.value["unit"]
        tolerance = item.value["tolerance"]
        name = f" of {measured[0].variable!r}" if measured else ""
        # "Daily" without a tolerance means every calendar day, at any hour.
        by_calendar = tolerance is None and in_whole_days(unit)
        by_sample: dict[str, dict[dt.datetime, int]] = defaultdict(dict)
        for i, (sample, time) in enumerate(zip(ids.values, times.values)):
            # A blank is no measurement. An unreadable value still is one.
            if (
                sample is None
                or time is None
                or any(c.values[i] is None and i not in c.problems for c in measured)
            ):
                continue
            if by_calendar:
                time = dt.datetime.combine(time, dt.time())
            by_sample[plain_label(sample)].setdefault(time, i)

        pairs = []
        for records in by_sample.values():
            ordered = sorted(records)
            pairs += [
                (start, end, records[end]) for start, end in zip(ordered, ordered[1:])
            ]
        if not pairs:
            yield self._not_checked(
                item, f"No sample has two dated measurements{name}.", times
            )
            return

        dates_only = _have_no_clock(times)
        if dates_only and is_shorter_than_a_day(every, unit):
            yield self._not_checked(
                item,
                "The dates have no clock time, but the interval is under a day.",
                times,
            )
            return
        # A date without a time could mean any moment of that day.
        doubt = DAY if dates_only and not in_whole_days(unit) else dt.timedelta()
        if later(pairs[0][0], every - (tolerance or 0), unit) is None or (
            later(pairs[0][0], every + (tolerance or 0), unit) is None
        ):
            yield self._not_checked(item, "The interval has no exact length.", times)
            return
        wrong = []
        for start, end, index in pairs:
            earliest = later(start, every - (tolerance or 0), unit)
            latest = later(start, every + (tolerance or 0), unit)
            leeway = month_end_leeway(unit, start, end) or doubt
            is_early = earliest is not None and end + leeway < earliest
            is_late = latest is not None and end - leeway > latest
            if doubt:  # exactly one day apart is still possible
                is_early = is_early or (
                    earliest is not None and end + leeway == earliest
                )
                is_late = is_late or (latest is not None and end - leeway == latest)
            if is_early or is_late:
                wrong.append((index, end - start))
        if not wrong:
            return
        wrong.sort()
        gaps = dict(wrong)
        indexes = list(gaps)
        found = affected(self._copy, times, indexes)
        found["examples"] = examples(self._copy, indexes, lambda i: describe(gaps[i]))
        yield _finding(
            item,
            "measurement_interval_mismatch",
            # Without a stated tolerance, small differences may be acceptable.
            WARNING if tolerance is None or doubt else ERROR,
            description=(
                f"Some measurements{name} do not follow the planned interval. A longer "
                "gap can mean that a measurement is missing."
                + (" The methodology states no tolerance." if tolerance is None else "")
            ),
            detection_method=(
                "Compared the time between consecutive measurements of each sample. "
                "Each row is the later measurement."
            ),
            rule=(
                f"The verified interval is every {_plain(every)} {unit}(s)"
                + (f" ± {_plain(tolerance)}." if tolerance is not None else ".")
            ),
            evidence={
                "requirement": item.value,
                "gaps_checked": len(pairs),
                "gaps_different": len(wrong),
                "dates_without_clock_time": dates_only,
                "variable": measured[0].variable if measured else None,
            },
            **found,
        )

    # Duration

    def _duration(self, item: MethodologyRequirement) -> Iterator[Finding]:
        times = self._roles.get(ColumnRole.TIMESTAMP)
        if times is None:
            yield self._not_checked(item, "No column is confirmed as the time.")
            return
        dates = [(t, i) for i, t in enumerate(times.values) if t is not None]
        if times.kind is not PreparedKind.DATE or not dates:
            yield self._not_checked(item, "The time column holds no dates.", times)
            return
        # Samples may start at different times, so each one is followed separately.
        ids = self._roles.get(ColumnRole.SAMPLE_ID)
        by_sample = defaultdict(list)
        for time, i in dates:
            if ids is None or ids.values[i] is not None:
                by_sample[plain_label(ids.values[i]) if ids else None].append(time)
        if not by_sample:
            yield self._not_checked(item, "No dated record has a sample ID.", times)
            return
        start, end = max(
            ((min(found), max(found)) for found in by_sample.values()),
            key=lambda span: span[1] - span[0],
        )
        amount, unit = item.value["amount"], item.value["unit"]
        planned = later(start, amount, unit)
        if planned is None:
            yield self._not_checked(item, "The duration has no exact length.", times)
            return
        # Measuring weekly for 6 weeks can cover only 5 weeks, and dates without a
        # clock time are uncertain by a day.
        slack = max(
            [
                DAY if _have_no_clock(times) else dt.timedelta(),
                month_end_leeway(unit, start, end),
                *(
                    following - start
                    for r in self.by_kind[RequirementKind.MEASUREMENT_INTERVAL]
                    if (following := later(start, r.value["every"], r.value["unit"]))
                ),
            ]
        )
        if abs(end - planned) <= slack:
            return
        is_shorter = end < planned
        yield _finding(
            item,
            "duration_shorter" if is_shorter else "duration_longer",
            WARNING,
            description=(
                "The measurements cover less time than planned. Later records may be "
                "missing; this does not prove that the experiment ended early."
                if is_shorter
                else "The measurements cover more time than planned."
            ),
            detection_method=(
                "Compared the longest time between a sample's first and last records "
                "with the plan."
                if ids
                else "Compared the time between the first and last records with the plan."
            ),
            rule=f"The verified duration is {_plain(amount)} {unit}(s).",
            column=times,
            evidence={
                "requirement": item.value,
                "first": start.isoformat(),
                "last": end.isoformat(),
                "covered": describe(end - start),
                "allowed_difference": describe(slack),
            },
        )

    # Expected ranges

    def _range(self, item: MethodologyRequirement) -> Iterator[Finding]:
        name, low, high = (item.value[key] for key in ("variable", "min", "max"))
        column = self._variables.get(plain_label(name))
        if column is None:
            yield self._not_checked(
                item, f"No column is confirmed as the variable {name!r}."
            )
            return
        if column.kind is not PreparedKind.NUMBER:
            yield self._not_checked(item, "The column does not hold numbers.", column)
            return
        unit = item.value["unit"] or self._units.get(plain_label(name))
        if unit and column.unit and not equivalent(unit, column.unit):
            yield self._not_checked(
                item,
                f"The range is in {unit!r} and the column in {column.unit!r}. No values "
                "were converted.",
                column,
                possible_conversion=possible_conversion(column.unit, unit),
            )
            return
        outside = [
            i
            for i, value in enumerate(column.values)
            if value is not None
            and (
                (low is not None and value < low) or (high is not None and value > high)
            )
        ]
        if not outside:
            return
        units_known = bool(unit) == bool(column.unit)
        limits = " and ".join(
            text
            for text in (
                f"at least {_plain(low)}" if low is not None else "",
                f"at most {_plain(high)}" if high is not None else "",
            )
            if text
        )
        yield _finding(
            item,
            "outside_expected_range",
            ERROR if units_known else WARNING,
            description=(
                f"Some values of {name!r} are outside the range in the methodology."
                + ("" if units_known else " One of the units is not stated.")
            ),
            detection_method="Compared every number with the verified limits.",
            rule=f"{name!r} should be {limits}{f' {unit}' if unit else ''}.",
            evidence={
                "min": low,
                "max": high,
                "unit": unit,
                "column_unit": column.unit,
            },
            **affected(self._copy, column, outside),
        )


def _plain(number: float) -> str:
    return str(int(number)) if number == int(number) else str(number)


def _have_no_clock(times: PreparedColumn) -> bool:
    return all(t.time() == dt.time() for t in times.values if t is not None)
