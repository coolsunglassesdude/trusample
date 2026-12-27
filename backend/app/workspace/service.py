"""What the dashboard, project lists and project overviews show.

Read-only. Every number is worked out from the stored records when it is asked for, so it
can't disagree with them.

Named datasets do not exist yet, so a dataset is named after its first file. Validation
runs do not refer to documents yet, but to the methodology versions of the first endpoints.
"""

import uuid
from collections import Counter, defaultdict
from collections.abc import Collection, Iterable, Sequence
from dataclasses import dataclass
from datetime import datetime
from pathlib import PurePath

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.database.brain_repositories import ExperimentRepository
from app.database.models import (
    ActivityEvent,
    ActivityType,
    Dataset,
    Document,
    DocumentCategory,
    DocumentStatus,
    Experiment,
    MethodologyRequirement,
    MethodologyStatus,
    MethodologyVersion,
    Project,
    ProjectFile,
    ProjectMember,
    RunStatus,
    ValidationRun,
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
class DatasetVersion:
    """One uploaded file. All versions of a dataset share ``dataset_id``."""

    record_id: uuid.UUID
    dataset_id: uuid.UUID
    project_id: uuid.UUID
    experiment_id: uuid.UUID
    name: str
    version: int
    filename: str
    uploaded_at: datetime


@dataclass(frozen=True)
class RunView:
    id: uuid.UUID
    project_id: uuid.UUID
    project_name: str
    experiment_id: uuid.UUID
    dataset: DatasetVersion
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
    recent_uploads: Sequence[DatasetVersion]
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
            experiment_id = records.versions[run.dataset_id].experiment_id
            latest_status.setdefault(experiment_id, run.status)
        uploads = sorted(
            records.versions.values(), key=lambda v: v.uploaded_at, reverse=True
        )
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
            recent_uploads=uploads[:3],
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
        datasets = self._session.execute(
            select(
                Dataset.id,
                Dataset.project_id,
                Dataset.experiment_id,
                Dataset.replaces_dataset_id,
                ProjectFile.original_filename,
                ProjectFile.uploaded_at,
            )
            .join(ProjectFile, ProjectFile.id == Dataset.file_id)
            .where(Dataset.project_id.in_(ids))
            .order_by(Dataset.created_at, Dataset.id)
        ).all()
        runs = self._session.execute(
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
            .order_by(ValidationRun.created_at.desc(), ValidationRun.id)
        ).all()
        experiments = self._session.execute(
            select(Experiment.project_id, func.count())
            .where(Experiment.project_id.in_(ids))
            .group_by(Experiment.project_id)
        ).all()
        return _Records(
            projects={project.id: project for project in projects},
            versions={v.record_id: v for v in _number_versions(datasets)},
            runs=runs,
            experiment_counts=Counter(dict(tuple(row) for row in experiments)),
        )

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

    def _run_views(self, records: "_Records", runs: Sequence) -> Sequence[RunView]:
        ids = {run.methodology_version_id for run in runs} - {None}
        versions = self._session.scalars(
            select(MethodologyVersion).where(MethodologyVersion.id.in_(ids))
        ).all()
        methodology = self._methodology_refs(versions)
        return [
            RunView(
                id=run.id,
                project_id=run.project_id,
                project_name=records.projects[run.project_id].name,
                experiment_id=records.versions[run.dataset_id].experiment_id,
                dataset=records.versions[run.dataset_id],
                methodology=methodology.get(run.methodology_version_id),
                status=run.status,
                started_at=run.created_at,
                finding_counts={
                    "error": run.error_count,
                    "warning": run.warning_count,
                    "information": run.information_count,
                    "needs_review": 0,  # no check reports this severity yet
                }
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
                return MethodologyRef(
                    document_id=document.id,
                    filename=file.original_filename,
                    version=file.version,
                    verified=document.verified is True,
                )
    return None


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
class _Records:
    """What some projects contain, without the large columns."""

    projects: dict[uuid.UUID, Project]
    versions: dict[uuid.UUID, DatasetVersion]  # by ``record_id``
    runs: Sequence  # rows of ValidationRun columns, newest first
    experiment_counts: Counter

    def datasets(self) -> list[DatasetVersion]:
        """The first version of every dataset."""
        return [version for version in self.versions.values() if version.version == 1]

    def statistics(self) -> Statistics:
        # A newer completed run replaces older ones, so each dataset counts once.
        latest = {}
        for run in self.runs:
            if run.status is RunStatus.COMPLETED:
                latest.setdefault(self.versions[run.dataset_id].dataset_id, run)
        return Statistics(
            projects=len(self.projects),
            experiments=self.experiment_counts.total(),
            datasets=len(self.datasets()),
            validation_runs=len(self.runs),
            # Information is only worth knowing, so it never counts.
            open_findings=sum(
                run.error_count + run.warning_count for run in latest.values()
            ),
        )


def _number_versions(rows: Sequence) -> Iterable[DatasetVersion]:
    """``rows`` are datasets, oldest first. A replacement is a newer version."""
    first_of: dict[uuid.UUID, DatasetVersion] = {}
    counts: Counter[uuid.UUID] = Counter()
    for row in rows:
        first = first_of.get(row.replaces_dataset_id)
        dataset_id = first.dataset_id if first else row.id
        counts[dataset_id] += 1
        version = DatasetVersion(
            record_id=row.id,
            dataset_id=dataset_id,
            project_id=row.project_id,
            experiment_id=row.experiment_id,
            name=first.name if first else PurePath(row.original_filename).stem,
            version=counts[dataset_id],
            filename=row.original_filename,
            uploaded_at=row.uploaded_at,
        )
        first_of[row.id] = first or version
        yield version
