"""Response shapes for the consolidated issue report."""

import uuid
from typing import Any, Self

from pydantic import BaseModel, ConfigDict

from app.api.brain_schemas import SourceFile
from app.api.validation_schemas import IssueRecord, IssueTotals, RunRecord
from app.issues.consolidation import ConsolidatedIssue
from app.issues.service import IssueReport


class DuplicateFinding(BaseModel):
    """A finding merged into an issue. Everything not shown here is identical."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    description: str
    evidence: dict[str, Any]


class ConsolidatedIssueRecord(IssueRecord):
    dataset_id: uuid.UUID
    duplicates: list[DuplicateFinding]

    @classmethod
    def from_issue(cls, issue: ConsolidatedIssue, dataset_id: uuid.UUID) -> Self:
        record = IssueRecord.from_view(issue.view)
        return cls(
            **dict(record),
            dataset_id=dataset_id,
            duplicates=[DuplicateFinding.model_validate(d) for d in issue.duplicates],
        )


class IssueReportRecord(BaseModel):
    # Includes the rule set, methodology version, mapping, and checks not run. Its
    # totals count single findings, before duplicates were merged.
    run: RunRecord
    dataset_file: SourceFile
    sheet_name: str | None
    totals: IssueTotals  # of the issues, on all pages
    total: int
    issues: list[ConsolidatedIssueRecord]

    @classmethod
    def from_report(cls, report: IssueReport, *, limit: int, offset: int) -> Self:
        dataset = report.dataset.dataset
        return cls(
            run=RunRecord.from_view(report.run),
            dataset_file=SourceFile.from_file(
                report.dataset.file, report.dataset.latest_file_version
            ),
            sheet_name=dataset.sheet_name,
            totals=IssueTotals(**{s.value: n for s, n in report.totals.items()}),
            total=len(report.issues),
            issues=[
                ConsolidatedIssueRecord.from_issue(issue, dataset.id)
                for issue in report.issues[offset : offset + limit]
            ],
        )
