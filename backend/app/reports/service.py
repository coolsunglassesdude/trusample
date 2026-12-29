"""Reports of finished validation runs.

What a report says is saved when it is requested, so later reviews and explanations can't
change it. A background job then only prints it as a PDF. No report is ever replaced.
"""

import io
import logging
import re
import uuid
from collections.abc import Sequence
from dataclasses import dataclass
from typing import BinaryIO

from sqlalchemy import select, update
from sqlalchemy.orm import Session, defer

from app.activity.log import record_activity
from app.checks.service import DatasetRunService, RunView
from app.database.models import (
    ActivityType,
    DatasetRun,
    Project,
    Report,
    ReportStatus,
    ReportType,
    RunStatus,
    report_code,
    run_code,
    utc_now,
)
from app.database.numbers import next_number
from app.dataset.versions import DatasetVersionService
from app.explanation.findings import FindingExplanationService
from app.ingestion.storage import OriginalStorage
from app.jobs.queue import JobFailure, JobKind, JobQueue
from app.project_brain.errors import ConflictError, InvalidError, NotFoundError
from app.project_brain.transactions import transaction
from app.reports.content import Source, includes_explanations, write_content
from app.reports.pdf import render_pdf
from app.usage import UsageLimits

# Log IDs only: reports hold research content.
logger = logging.getLogger(__name__)

WRITE_REPORT = "write_report"
_ATTEMPTS = 5


@dataclass(frozen=True)
class ReportView:
    report: Report
    run: RunView


class ReportService:
    """Callers must already have checked access to the project."""

    def __init__(
        self,
        session: Session,
        storage: OriginalStorage,
        versions: DatasetVersionService,
        runs: DatasetRunService,
        explanations: FindingExplanationService,
        jobs: JobQueue,
        usage: UsageLimits,
    ):
        self._session = session
        self._storage = storage
        self._versions = versions
        self._runs = runs
        self._explanations = explanations
        self._jobs = jobs
        self._usage = usage

    # Reading

    def list(self, project_id: uuid.UUID) -> Sequence[ReportView]:
        """Every version, the newest first."""
        runs = {view.run.id: view for view in self._runs.list(project_id)}
        reports = self._session.scalars(
            select(Report)
            .where(Report.project_id == project_id)
            .order_by(Report.requested_at.desc(), Report.number.desc())
            .options(defer(Report.sections))
        )
        return [ReportView(report, runs[report.run_id]) for report in reports]

    def get(self, project_id: uuid.UUID, code: str) -> ReportView:
        match = re.fullmatch(r"RP-(\d{4,9})", code, re.ASCII)
        row = None
        if match and report_code(int(match[1])) == code:
            row = self._session.scalar(
                select(Report)
                .where(Report.project_id == project_id, Report.number == int(match[1]))
                .execution_options(populate_existing=True)
            )
        if row is None:
            raise NotFoundError("report_not_found", "This report does not exist.")
        run = self._session.get_one(DatasetRun, row.run_id)
        return ReportView(row, self._runs.get(project_id, run_code(run.number)))

    def open_pdf(self, project_id: uuid.UUID, code: str) -> tuple[ReportView, BinaryIO]:
        """The file as it was written. The caller must close the stream."""
        view = self.get(project_id, code)
        if view.report.status is not ReportStatus.READY:
            raise ConflictError(
                "report_not_ready", "This report is not ready to download."
            )
        try:
            return view, self._storage.open(view.report.storage_key)
        except FileNotFoundError:
            logger.error("Report file missing id=%s", view.report.id)
            raise NotFoundError(
                "report_missing", "The file of this report could not be found."
            ) from None

    # Requesting

    def request(
        self, project_id: uuid.UUID, run_id: str, type: ReportType, *, user_id: str
    ) -> ReportView:
        """Save what the report says, and queue the PDF."""
        for attempt in range(1, _ATTEMPTS + 1):
            try:
                with self._saving():
                    report = self._add(project_id, run_id, type, user_id)
                break
            except ConflictError as error:
                # Another report may have taken the same number.
                if error.code != "edit_conflict" or attempt == _ATTEMPTS:
                    raise
        logger.info("Report queued id=%s run=%s", report.id, report.run_id)
        return self.get(project_id, report_code(report.number))

    def _add(
        self, project_id: uuid.UUID, run_id: str, type: ReportType, user_id: str
    ) -> Report:
        explanations = self._explanations.get(project_id, run_id)
        run = explanations.results.run
        if run.run.status is not RunStatus.COMPLETED:
            raise InvalidError(
                "run_not_completed", "Reports are available once a run completes."
            )
        source = Source(
            project=self._session.get_one(Project, project_id),
            dataset=self._versions.get(project_id, run.dataset.id, run.version),
            explanations=explanations,
        )
        if includes_explanations(type) and not source.latest:
            raise InvalidError(
                "no_explanations", "This run has no AI explanations to include."
            )
        earlier = self._session.execute(
            select(Report.version, Report.status).where(
                Report.run_id == run.run.id, Report.type == type
            )
        ).all()
        if any(status is ReportStatus.GENERATING for _, status in earlier):
            raise ConflictError(
                "report_in_progress", "This report is already being generated."
            )
        number = next_number(self._session, Report)
        version = max((version for version, _ in earlier), default=0) + 1
        now = utc_now()
        content = write_content(
            source, type, code=report_code(number), version=version, requested_at=now
        )
        report = Report(
            id=uuid.uuid4(),
            number=number,
            project_id=project_id,
            run_id=run.run.id,
            type=type,
            version=version,
            status=ReportStatus.GENERATING,
            name=content.name,
            summary=content.summary,
            sections=content.sections,
            requested_by=user_id,
            requested_at=now,
        )
        self._session.add(report)
        self._jobs.add(
            self._session, WRITE_REPORT, {"report_id": str(report.id)}, user_id=user_id
        )
        self._usage.add_report(user_id)
        return report

    def _saving(self):
        return _saving(self._session)


class ReportWriter:
    """Prints a requested report, in a background job."""

    def __init__(self, session: Session, storage: OriginalStorage):
        self._session = session
        self._storage = storage

    def process(self, report_id: uuid.UUID) -> None:
        report = self._session.get(Report, report_id)
        if report is None or report.status is not ReportStatus.GENERATING:
            return
        code = report_code(report.number)
        self._session.commit()  # no transaction is open during the work
        pdf = render_pdf(
            report.name, f"TruSample {code} v{report.version}", report.sections
        )
        # Another name each time: an interrupted attempt may have left a file.
        key = f"{report.project_id}/reports/{uuid.uuid4()}.pdf"
        stored = self._storage.save(key, io.BytesIO(pdf))
        is_saved = False
        try:
            now = utc_now()
            with _saving(self._session):
                is_first = self._update(
                    report_id,
                    status=ReportStatus.READY,
                    storage_key=key,
                    size_bytes=stored.size_bytes,
                    completed_at=now,
                )
                if is_first:
                    record_activity(
                        self._session,
                        report.project_id,
                        ActivityType.REPORT_GENERATED,
                        subject=f"{report.name} ({code})",
                        user_id=report.requested_by,
                        occurred_at=now,
                    )
            is_saved = is_first
        finally:
            if not is_saved:
                self._storage.discard(key)
        if is_saved:
            logger.info("Report written id=%s bytes=%d", report_id, stored.size_bytes)

    def mark_failed(self, report_id: uuid.UUID) -> None:
        """Without committing."""
        self._update(
            report_id,
            status=ReportStatus.FAILED,
            failure_reason="The PDF could not be created.",
        )

    def _update(self, report_id: uuid.UUID, **values) -> bool:
        """Change a report that has not finished. Return False if it has."""
        changed = self._session.execute(
            update(Report)
            .where(Report.id == report_id, Report.status == ReportStatus.GENERATING)
            .values(**values)
            .execution_options(synchronize_session=False)
        )
        return changed.rowcount == 1


def _saving(session: Session):
    return transaction(
        session, "edit_conflict", "Something changed meanwhile. Try again."
    )


def register_report_jobs(jobs: JobQueue, storage: OriginalStorage) -> None:
    def run(session: Session, payload: dict) -> None:
        ReportWriter(session, storage).process(uuid.UUID(payload["report_id"]))

    def on_failure(session: Session, payload: dict, failure: JobFailure) -> None:
        ReportWriter(session, storage).mark_failed(uuid.UUID(payload["report_id"]))

    jobs.register(WRITE_REPORT, JobKind(run, on_failure))
