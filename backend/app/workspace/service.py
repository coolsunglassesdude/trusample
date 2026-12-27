"""What the dashboard, project lists and project overviews show.

Read-only. Every number is worked out from the stored records when it is asked for, so it
can't disagree with them.

Runs of the first endpoints (``ValidationRun``) are counted too. They refer to methodology
versions instead of documents.
"""

import uuid
from collections import Counter, defaultdict
from collections.abc import Collection, Sequence
from dataclasses import dataclass
from datetime import datetime

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.database.brain_repositories import ExperimentRepository
from app.database.models import (
    ActivityEvent,
    ActivityType,
    DatasetRun,
    DatasetVersion,
    Document,
    DocumentCategory,
    DocumentStatus,
    Experiment,
    FindingReview,
    FindingReviewStatus,
    MethodologyRequirement,
    MethodologyStatus,
    MethodologyVersion,
    NamedDataset,
    Project,
    ProjectFile,
    ProjectMember,
    RunFinding,
    RunStatus,
    Severity,
    ValidationRun,
    run_code,
)


@dataclass(frozen=True)
class ProjectView:
    project: Project
    experiment_count: int
    dataset_count: int
    last_activity_at: datetime


@dataclass(frozen=True)
class Statistics:
    projects: int
    experiments: int
    datasets: int
    validation_runs: int
    open_findings: int


@dataclass(frozen=True)
class MethodologyRef:
    document_id: uuid.UUID
    filename: str
    version: int
    verified: bool


@dataclass(frozen=True)
class UploadView:
    """One version of a dataset."""

    table_id: uuid.UUID | None  # what runs of the first endpoints refer to
    dataset_id: uuid.UUID
    project_id: uuid.UUID
    experiment_id: uuid.UUID
    name: str
    version: int
    filename: str
    uploaded_at: datetime
    version_id: uuid.UUID


@dataclass(frozen=True)
class RunView:
    id: str
    project_id: uuid.UUID
    project_name: str
    experiment_id: uuid.UUID
    dataset: UploadView
    methodology: MethodologyRef | None
    status: RunStatus
    started_at: datetime
    # None until the run completes. A failed run has no counts.
    finding_counts: dict[str, int] | None


@dataclass(frozen=True)
class ExperimentView:
    experiment: Experiment
    methodology: MethodologyRef | None
    dataset_count: int
    latest_run_status: RunStatus | None


@dataclass(frozen=True)
class BrainView:
    status: str
    methodology_documents: int
    context_documents: int

    @property
    def total_documents(self) -> int:
        return self.methodology_documents + self.context_documents


@dataclass(frozen=True)
class EventView:
    id: uuid.UUID
    type: ActivityType
    project_id: uuid.UUID
    project_name: str
    subject: str
    occurred_at: datetime


@dataclass(frozen=True)
class DashboardView:
    statistics: Statistics
    recent_projects: Sequence[ProjectView]
    recent_activity: Sequence[EventView]
    recent_runs: Sequence[RunView]


@dataclass(frozen=True)
class ProjectOverview:
    statistics: Statistics
    experiments: Sequence[ExperimentView]
    brain: BrainView
    recent_uploads: Sequence[UploadView]
    recent_runs: Sequence[RunView]
    recent_activity: Sequence[EventView]


class WorkspaceService:
    def __init__(self, session: Session):
        self._session = session

    def dashboard(self, user_id: str) -> DashboardView:
        records = self._load(self._projects_of(user_id))
        return DashboardView(
            statistics=records.statistics(),
            recent_projects=self._project_views(records)[:4],
            recent_activity=self._events(records.projects.values(), limit=8)[0],
            recent_runs=self._run_views(records, records.runs[:5]),
        )

    def list_projects(self, user_id: str) -> Sequence[ProjectView]:
        """The user's projects, the one with the latest activity first."""
        return self._project_views(self._load(self._projects_of(user_id)))

    def project_overview(self, project_id: uuid.UUID) -> ProjectOverview:
        """The caller must already have checked access to the project."""
        records = self._load([self._session.get_one(Project, project_id)])
        documents = self._documents(project_id)
        dataset_counts = Counter(d.experiment_id for d in records.datasets())
        latest_status: dict[uuid.UUID, RunStatus] = {}
        for run in records.runs:  # newest first
            latest_status.setdefault(run.dataset.experiment_id, run.status)
        return ProjectOverview(
            statistics=records.statistics(),
            experiments=[
                ExperimentView(
                    experiment,
                    _methodology_for(experiment.id, documents),
                    dataset_counts[experiment.id],
                    latest_status.get(experiment.id),
                )
                for experiment in ExperimentRepository(self._session).list(project_id)
            ],
            brain=_brain([document for document, _ in documents]),
            recent_uploads=records.uploads[:3],
            recent_runs=self._run_views(records, records.runs[:5]),
            recent_activity=self._events(records.projects.values(), limit=6)[0],
        )

    def activity(
        self,
        user_id: str,
        *,
        project_id: uuid.UUID | None,
        type: ActivityType | None,
        page: int,
        page_size: int,
    ) -> tuple[Sequence[EventView], int]:
        """One page of the events in the user's projects, and the total number."""
        projects = self._projects_of(user_id)
        if project_id:
            projects = [project for project in projects if project.id == project_id]
        return self._events(
            projects, type=type, limit=page_size, offset=(page - 1) * page_size
        )

    # Helpers

    def _projects_of(self, user_id: str) -> Sequence[Project]:
        return self._session.scalars(
            select(Project)
            .join(ProjectMember, ProjectMember.project_id == Project.id)
            .where(ProjectMember.user_id == user_id)
        ).all()

    def _load(self, projects: Sequence[Project]) -> "_Records":
        ids = [project.id for project in projects]
        # Single columns, because inspections, mappings and checks can be large.
        uploads = self._session.execute(
            select(
                DatasetVersion.table_id,
                NamedDataset.id,
                NamedDataset.project_id,
                NamedDataset.experiment_id,
                NamedDataset.name,
                DatasetVersion.version,
                ProjectFile.original_filename,
                ProjectFile.uploaded_at,
                DatasetVersion.id,
            )
            .join(NamedDataset, NamedDataset.id == DatasetVersion.dataset_id)
            .join(ProjectFile, ProjectFile.id == DatasetVersion.file_id)
            .where(NamedDataset.project_id.in_(ids))
            .order_by(
                ProjectFile.uploaded_at.desc(),
                DatasetVersion.version.desc(),
                DatasetVersion.id,
            )
        ).all()
        views = [UploadView(*row) for row in uploads]
        older_runs = self._session.execute(
            select(
                ValidationRun.id,
                ValidationRun.project_id,
                ValidationRun.dataset_id,
                ValidationRun.methodology_version_id,
                ValidationRun.status,
                ValidationRun.error_count,
                ValidationRun.warning_count,
                ValidationRun.information_count,
                ValidationRun.created_at,
            )
            .where(ValidationRun.project_id.in_(ids))
        ).all()
        tables = {upload.table_id: upload for upload in views}
        runs = self._runs(ids, views) + [
            _Run(
                id=str(run.id),
                dataset=tables[run.dataset_id],
                document_id=None,
                methodology_version_id=run.methodology_version_id,
                status=run.status,
                started_at=run.created_at,
                counts={
                    "error": run.error_count,
                    "warning": run.warning_count,
                    "information": run.information_count,
                    "needs_review": 0,  # no older check reports this severity
                },
                settled=0,
            )
            for run in older_runs
        ]
        experiments = self._session.execute(
            select(Experiment.project_id, func.count())
            .where(Experiment.project_id.in_(ids))
            .group_by(Experiment.project_id)
        ).all()
        return _Records(
            projects={project.id: project for project in projects},
            uploads=views,
            runs=sorted(runs, key=lambda run: (run.started_at, run.id), reverse=True),
            experiment_counts=Counter(dict(tuple(row) for row in experiments)),
        )

    def _runs(
        self, project_ids: Sequence[uuid.UUID], uploads: Sequence[UploadView]
    ) -> list["_Run"]:
        rows = self._session.execute(
            select(
                DatasetRun.id,
                DatasetRun.number,
                DatasetRun.version_id,
                DatasetRun.document_id,
                DatasetRun.status,
                DatasetRun.started_at,
                DatasetRun.error_count,
                DatasetRun.warning_count,
                DatasetRun.information_count,
                DatasetRun.needs_review_count,
            ).where(DatasetRun.project_id.in_(project_ids))
        ).all()
        settled = dict(
            tuple(row)
            for row in self._session.execute(
                select(RunFinding.run_id, func.count())
                .join(FindingReview, FindingReview.finding_id == RunFinding.id)
                .join(DatasetRun, DatasetRun.id == RunFinding.run_id)
                .where(
                    DatasetRun.project_id.in_(project_ids),
                    RunFinding.severity != Severity.INFORMATION,
                    FindingReview.status.in_(
                        (FindingReviewStatus.REVIEWED, FindingReviewStatus.NOT_APPLICABLE)
                    ),
                )
                .group_by(RunFinding.run_id)
            )
        )
        versions = {upload.version_id: upload for upload in uploads}
        return [
            _Run(
                id=run_code(run.number),
                dataset=versions[run.version_id],
                document_id=run.document_id,
                methodology_version_id=None,
                status=run.status,
                started_at=run.started_at,
                counts={
                    "error": run.error_count,
                    "warning": run.warning_count,
                    "information": run.information_count,
                    "needs_review": run.needs_review_count,
                },
                settled=settled.get(run.id, 0),
            )
            for run in rows
        ]

    def _project_views(self, records: "_Records") -> Sequence[ProjectView]:
        last_events = dict(
            tuple(row)
            for row in self._session.execute(
                select(ActivityEvent.project_id, func.max(ActivityEvent.occurred_at))
                .where(ActivityEvent.project_id.in_(records.projects))
                .group_by(ActivityEvent.project_id)
            )
        )
        dataset_counts = Counter(d.project_id for d in records.datasets())
        views = [
            ProjectView(
                project,
                records.experiment_counts[project.id],
                dataset_counts[project.id],
                last_events.get(project.id) or project.updated_at,
            )
            for project in records.projects.values()
        ]
        return sorted(views, key=lambda v: (v.last_activity_at, v.project.id), reverse=True)

    def _events(
        self,
        projects: Collection[Project],
        *,
        type: ActivityType | None = None,
        limit: int,
        offset: int = 0,
    ) -> tuple[Sequence[EventView], int]:
        names = {project.id: project.name for project in projects}
        wanted = [ActivityEvent.project_id.in_(names)]
        if type:
            wanted.append(ActivityEvent.type == type)
        events = self._session.scalars(
            select(ActivityEvent)
            .where(*wanted)
            .order_by(ActivityEvent.occurred_at.desc(), ActivityEvent.id)
            .limit(limit)
            .offset(offset)
        )
        total = self._session.scalar(
            select(func.count()).select_from(ActivityEvent).where(*wanted)
        )
        return [
            EventView(
                event.id,
                event.type,
                event.project_id,
                names[event.project_id],
                event.subject,
                event.occurred_at,
            )
            for event in events
        ], total or 0

    def _run_views(self, records: "_Records", runs: Sequence["_Run"]) -> list[RunView]:
        ids = {run.methodology_version_id for run in runs} - {None}
        versions = self._session.scalars(
            select(MethodologyVersion).where(MethodologyVersion.id.in_(ids))
        ).all()
        methodology: dict[uuid.UUID | None, MethodologyRef] = {
            **self._methodology_refs(versions)
        }
        documents = self._session.execute(
            select(Document, ProjectFile)
            .join(ProjectFile, ProjectFile.id == Document.file_id)
            .where(Document.id.in_({run.document_id for run in runs} - {None}))
        )
        for document, file in documents:
            methodology[document.id] = _document_ref(document, file)
        return [
            RunView(
                id=run.id,
                project_id=run.dataset.project_id,
                project_name=records.projects[run.dataset.project_id].name,
                experiment_id=run.dataset.experiment_id,
                dataset=run.dataset,
                methodology=methodology.get(
                    run.document_id or run.methodology_version_id
                ),
                status=run.status,
                started_at=run.started_at,
                finding_counts=run.counts
                if run.status is RunStatus.COMPLETED
                else None,
            )
            for run in runs
        ]

    def _documents(self, project_id: uuid.UUID) -> Sequence:
        """Pairs of a document and its file, the newest first."""
        return self._session.execute(
            select(Document, ProjectFile)
            .join(ProjectFile, ProjectFile.id == Document.file_id)
            .where(Document.project_id == project_id)
            .order_by(ProjectFile.uploaded_at.desc(), Document.id)
        ).all()

    def _methodology_refs(
        self, versions: Collection[MethodologyVersion]
    ) -> dict[uuid.UUID, MethodologyRef]:
        filenames = defaultdict(set)
        for version_id, filename in self._session.execute(
            select(
                MethodologyRequirement.methodology_version_id,
                ProjectFile.original_filename,
            )
            .join(ProjectFile, ProjectFile.id == MethodologyRequirement.source_file_id)
            .where(
                MethodologyRequirement.methodology_version_id.in_(
                    [version.id for version in versions]
                )
            )
        ):
            filenames[version_id].add(filename)
        return {
            version.id: MethodologyRef(
                document_id=version.id,
                # Requirements can also be written by hand, or come from several files.
                filename=next(iter(filenames[version.id]))
                if len(filenames[version.id]) == 1
                else "Methodology",
                version=version.version,
                verified=version.status is not MethodologyStatus.DRAFT,
            )
            for version in versions
        }


def _methodology_for(
    experiment_id: uuid.UUID, documents: Sequence
) -> MethodologyRef | None:
    """The newest that can be read. One for this experiment goes before a general one."""
    readable = [
        (document, file)
        for document, file in documents
        if document.category is DocumentCategory.METHODOLOGY
        and document.status in (DocumentStatus.PROCESSED, DocumentStatus.NEEDS_REVIEW)
    ]
    for wanted in (experiment_id, None):
        for document, file in readable:
            if document.experiment_id == wanted:
                return _document_ref(document, file)
    return None


def _document_ref(document: Document, file: ProjectFile) -> MethodologyRef:
    return MethodologyRef(
        document_id=document.id,
        filename=file.original_filename,
        version=file.version,
        verified=document.verified is True,
    )


def _brain(documents: Collection[Document]) -> BrainView:
    statuses = {document.status for document in documents}
    if not statuses:
        status = "empty"
    elif statuses & {DocumentStatus.NEEDS_REVIEW, DocumentStatus.FAILED}:
        status = "needs_review"
    elif DocumentStatus.PROCESSING in statuses:
        status = "processing"
    else:
        status = "ready"
    methodology = sum(d.category is DocumentCategory.METHODOLOGY for d in documents)
    return BrainView(status, methodology, len(documents) - methodology)


@dataclass(frozen=True)
class _Run:
    """A run of the first endpoints or of /api/v1, without its large columns."""

    id: str
    dataset: UploadView
    document_id: uuid.UUID | None
    methodology_version_id: uuid.UUID | None
    status: RunStatus
    started_at: datetime
    counts: dict[str, int]
    settled: int  # findings that a researcher marked as reviewed or not applicable


@dataclass(frozen=True)
class _Records:
    """What some projects contain, without the large columns."""

    projects: dict[uuid.UUID, Project]
    uploads: Sequence[UploadView]  # newest first
    runs: Sequence[_Run]  # newest first
    experiment_counts: Counter

    def datasets(self) -> list[UploadView]:
        """The first version of every dataset."""
        return [upload for upload in self.uploads if upload.version == 1]

    def statistics(self) -> Statistics:
        # A newer completed run replaces older ones, so each dataset counts once.
        latest: dict[uuid.UUID, _Run] = {}
        for run in self.runs:
            if run.status is RunStatus.COMPLETED:
                latest.setdefault(run.dataset.dataset_id, run)
        return Statistics(
            projects=len(self.projects),
            experiments=self.experiment_counts.total(),
            datasets=len(self.datasets()),
            validation_runs=len(self.runs),
            # Information is only worth knowing, so it never counts.
            open_findings=sum(
                sum(run.counts.values()) - run.counts["information"] - run.settled
                for run in latest.values()
            ),
        )
