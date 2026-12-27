"""Combines the findings of one validation run into a single list of issues.

It only checks, groups and counts what the checks recorded. It never adds a finding,
and never changes one.
"""

import json
from collections import Counter
from collections.abc import Hashable, Sequence
from dataclasses import dataclass

from app.database.models import (
    Severity,
    SourceEngine,
    ValidationIssue,
    ValidationRun,
)
from app.validation.service import IssueView


class InvalidFindingsError(Exception):
    """The stored findings are damaged. The message contains no values."""


@dataclass(frozen=True)
class ConsolidatedIssue:
    """One underlying problem. Its ID and details are those of ``view.issue``."""

    view: IssueView
    # Other findings about exactly the same problem, each kept as recorded.
    duplicates: list[ValidationIssue]


def consolidate(
    run: ValidationRun, views: Sequence[IssueView]
) -> list[ConsolidatedIssue]:
    """Check the findings and merge true duplicates, keeping the report's order."""
    _check(run, views)
    issues: dict[Hashable, ConsolidatedIssue] = {}
    for view in sorted(views, key=lambda view: view.issue.position):
        key = _same_problem_key(view.issue)
        if key in issues:
            issues[key].duplicates.append(view.issue)
        else:
            issues[key] = ConsolidatedIssue(view, [])
    return list(issues.values())


def count_severities(issues: Sequence[ConsolidatedIssue]) -> dict[Severity, int]:
    counts = Counter(issue.view.issue.severity for issue in issues)
    return {severity: counts[severity] for severity in Severity}


def _same_problem_key(issue: ValidationIssue) -> Hashable:
    """Findings are duplicates only if their keys are equal.

    The same rows or column are not enough: the engine, rule, requirement, severity
    and evidence must match too.
    """
    description, evidence = issue.description, issue.evidence
    if (
        issue.issue_type == "measurement_interval_mismatch"
        # Only then does the finding show every gap, so they can be compared.
        and len(issue.examples) == issue.row_count
    ):
        # One missed visit is reported once for each variable measured at it.
        description = None
        evidence = {k: v for k, v in evidence.items() if k != "variable"}
    return (
        issue.source_engine,
        issue.check_name,
        issue.issue_type,
        issue.severity,
        issue.requirement_id,
        issue.column_position,
        issue.rule,
        issue.detection_method,
        description,
        tuple(issue.rows),
        json.dumps([issue.examples, evidence], sort_keys=True),
    )


def _check(run: ValidationRun, views: Sequence[IssueView]) -> None:
    """Refuse damaged findings, because leaving one out would hide a problem."""
    for view in views:
        issue, requirement = view.issue, view.requirement
        texts = (
            issue.issue_type,
            issue.check_name,
            issue.description,
            issue.detection_method,
            issue.rule,
        )
        if issue.run_id != run.id:
            raise InvalidFindingsError("A finding belongs to another run.")
        if not isinstance(issue.severity, Severity) or not isinstance(
            issue.source_engine, SourceEngine
        ):
            raise InvalidFindingsError("A severity or source is not recognised.")
        if not all(text and text.strip() for text in texts):
            raise InvalidFindingsError("A finding has no type, description or rule.")
        if len(issue.rows) != issue.row_count:
            raise InvalidFindingsError("A finding's rows are incomplete.")
        if issue.requirement_id and (
            requirement is None
            or requirement.requirement.methodology_version_id
            != run.methodology_version_id
        ):
            raise InvalidFindingsError("A finding's requirement cannot be traced.")

    counts = Counter(view.issue.severity for view in views)
    recorded = (run.error_count, run.warning_count, run.information_count)
    if recorded != tuple(
        counts[s] for s in (Severity.ERROR, Severity.WARNING, Severity.INFORMATION)
    ):
        raise InvalidFindingsError("The findings do not match the run's totals.")
