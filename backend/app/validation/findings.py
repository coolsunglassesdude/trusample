"""The common shape of everything a check reports."""

import uuid
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from typing import Any

from app.database.models import Severity, SourceEngine
from app.dataset.display import Displayed, displayable
from app.dataset.preparation import PreparedColumn, WorkingCopy

# Increase this when a change to the rules can change their findings, so that
# reports made with different rules can be told apart.
RULE_SET_VERSION = 1

# Every affected row is recorded, but only this many of their values.
MAX_EXAMPLES = 20


@dataclass(frozen=True)
class Finding:
    """One detected problem. It never proposes a corrected value."""

    issue_type: str
    severity: Severity
    engine: SourceEngine
    check: str
    description: str
    detection_method: str
    rule: str  # what was expected, and why
    column: PreparedColumn | None = None  # None when it concerns the whole table
    rows: list[int] = field(default_factory=list)  # numbered as in the original
    # {"row": ..., "value": ...}: the first affected values, as written.
    examples: list[dict[str, Displayed]] = field(default_factory=list)
    evidence: dict[str, Any] = field(default_factory=dict)
    requirement_id: uuid.UUID | None = None


@dataclass(frozen=True)
class CheckResult:
    """Whether a check could run, so that silence is not mistaken for success."""

    engine: SourceEngine
    check: str
    not_run_reason: str | None = None


def affected(
    copy: WorkingCopy, column: PreparedColumn, indexes: Iterable[int]
) -> dict[str, Any]:
    """The column, rows and examples of a finding about single cells."""
    indexes = list(indexes)
    return {
        "column": column,
        "rows": [copy.row_numbers[i] for i in indexes],
        "examples": examples(copy, indexes, lambda i: column.originals[i]),
    }


def examples(
    copy: WorkingCopy, indexes: Iterable[int], value: Callable[[int], Any]
) -> list[dict[str, Displayed]]:
    return [
        {"row": copy.row_numbers[i], "value": displayable(value(i))}
        for i in list(indexes)[:MAX_EXAMPLES]
    ]


def plain_label(value: Any) -> str:
    """For comparing labels and IDs while ignoring case and extra spaces."""
    return " ".join(str(value).split()).casefold()
