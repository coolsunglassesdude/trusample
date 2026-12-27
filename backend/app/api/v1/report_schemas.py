"""Bodies for reports, as in the frontend's ``src/types/report.ts``."""

import uuid
from typing import Literal

from app.api.v1.project_schemas import DatasetVersionRef, MethodologyRef
from app.api.v1.schemas import Schema, Timestamp
from app.database.models import ReportStatus, ReportType, report_code, run_code
from app.reports.service import ReportView


class ReportInput(Schema):
    type: ReportType


class ReportSummary(Schema):
    id: str
    project_id: uuid.UUID
    name: str
    type: ReportType
    version: int
    run_id: str
    dataset: DatasetVersionRef
    methodology: MethodologyRef | None
    status: ReportStatus
    requested_at: Timestamp
    completed_at: Timestamp | None
    failure_reason: str | None
    size_bytes: int | None

    @staticmethod
    def fields_of(view: ReportView) -> dict:
        report, run = view.report, view.run
        return {
            "id": report_code(report.number),
            "project_id": report.project_id,
            "name": report.name,
            "type": report.type,
            "version": report.version,
            "run_id": run_code(run.run.number),
            "dataset": DatasetVersionRef(
                dataset_id=run.dataset.id, name=run.dataset.name, version=run.version
            ),
            "methodology": run.methodology,
            "status": report.status,
            "requested_at": report.requested_at,
            "completed_at": report.completed_at,
            "failure_reason": report.failure_reason,
            "size_bytes": report.size_bytes,
        }

    @classmethod
    def from_view(cls, view: ReportView) -> "ReportSummary":
        return cls(**cls.fields_of(view))


class ReportFact(Schema):
    label: str
    value: str


class ReportSection(Schema):
    level: Literal[1, 2, 3]
    title: str
    paragraphs: list[str] = []
    facts: list[ReportFact] = []
    items: list[str] = []


class ReportDetails(ReportSummary):
    summary: str
    # The same content as the PDF. Both are empty until the report is ready.
    sections: list[ReportSection]

    @classmethod
    def from_view(cls, view: ReportView) -> "ReportDetails":
        is_ready = view.report.status is ReportStatus.READY
        return cls(
            **cls.fields_of(view),
            summary=view.report.summary if is_ready else "",
            sections=view.report.sections if is_ready else [],
        )
