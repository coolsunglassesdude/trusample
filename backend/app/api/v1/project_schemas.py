"""Bodies for projects, experiments and activity, as in the frontend's ``src/types``."""

import uuid
from typing import Literal

from pydantic import Field

from app.api.v1.schemas import Name, Schema, Timestamp, text_up_to
from app.database.models import (
    ActivityType,
    ProjectStatus,
    ResearchCategory,
    RunStatus,
)
from app.workspace.service import (
    DashboardView,
    ExperimentView,
    ProjectOverview,
    ProjectView,
)

Description = text_up_to(500)


class ProjectInput(Schema):
    name: Name
    description: Description
    category: ResearchCategory
    status: ProjectStatus


class ProjectRecord(Schema):
    id: uuid.UUID
    name: str
    description: str
    category: ResearchCategory
    status: ProjectStatus
    created_at: Timestamp
    updated_at: Timestamp


class ProjectSummary(ProjectRecord):
    experiment_count: int
    dataset_count: int
    last_activity_at: Timestamp

    @classmethod
    def from_view(cls, view: ProjectView) -> "ProjectSummary":
        return cls(
            **dict(ProjectRecord.model_validate(view.project)),
            experiment_count=view.experiment_count,
            dataset_count=view.dataset_count,
            last_activity_at=view.last_activity_at,
        )


class ExperimentInput(Schema):
    name: Name
    description: Description


class ExperimentRecord(Schema):
    id: uuid.UUID
    project_id: uuid.UUID
    name: str
    description: str
    created_at: Timestamp


class MethodologyRef(Schema):
    document_id: uuid.UUID
    filename: str
    version: int
    verified: bool


class ExperimentSummary(ExperimentRecord):
    methodology: MethodologyRef | None
    dataset_count: int
    latest_run_status: RunStatus | None

    @classmethod
    def from_view(cls, view: ExperimentView) -> "ExperimentSummary":
        return cls(
            **dict(ExperimentRecord.model_validate(view.experiment)),
            methodology=view.methodology,
            dataset_count=view.dataset_count,
            latest_run_status=view.latest_run_status,
        )


class DatasetVersionRef(Schema):
    dataset_id: uuid.UUID
    name: str
    version: int


class RecentUpload(DatasetVersionRef):
    filename: str
    uploaded_at: Timestamp


class FindingCounts(Schema):
    error: int
    warning: int
    information: int
    # The frontend writes this one, a severity, in snake_case.
    needs_review: int = Field(alias="needs_review")


class RunSummary(Schema):
    id: uuid.UUID
    project_id: uuid.UUID
    project_name: str
    experiment_id: uuid.UUID
    dataset: DatasetVersionRef
    methodology: MethodologyRef | None
    status: RunStatus
    started_at: Timestamp
    finding_counts: FindingCounts | None


class ActivityEvent(Schema):
    id: uuid.UUID
    type: ActivityType
    project_id: uuid.UUID
    project_name: str
    subject: str
    occurred_at: Timestamp


class ActivityPage(Schema):
    items: list[ActivityEvent]
    total: int


class ProjectStatistics(Schema):
    experiments: int
    datasets: int
    validation_runs: int
    open_findings: int


class BrainSummary(Schema):
    status: Literal["empty", "processing", "needs_review", "ready"]
    total_documents: int
    methodology_documents: int
    context_documents: int


class ProjectOverviewRecord(Schema):
    statistics: ProjectStatistics
    experiments: list[ExperimentSummary]
    brain: BrainSummary
    recent_uploads: list[RecentUpload]
    recent_runs: list[RunSummary]
    recent_activity: list[ActivityEvent]

    @classmethod
    def from_view(cls, view: ProjectOverview) -> "ProjectOverviewRecord":
        return cls(
            statistics=view.statistics,
            experiments=[ExperimentSummary.from_view(e) for e in view.experiments],
            brain=view.brain,
            recent_uploads=view.recent_uploads,
            recent_runs=view.recent_runs,
            recent_activity=view.recent_activity,
        )


class DashboardStatistics(Schema):
    projects: int
    datasets: int
    validation_runs: int
    issues_requiring_review: int


class DashboardOverview(Schema):
    statistics: DashboardStatistics
    recent_projects: list[ProjectSummary]
    recent_activity: list[ActivityEvent]
    recent_runs: list[RunSummary]

    @classmethod
    def from_view(cls, view: DashboardView) -> "DashboardOverview":
        return cls(
            statistics=DashboardStatistics(
                projects=view.statistics.projects,
                datasets=view.statistics.datasets,
                validation_runs=view.statistics.validation_runs,
                issues_requiring_review=view.statistics.open_findings,
            ),
            recent_projects=[ProjectSummary.from_view(p) for p in view.recent_projects],
            recent_activity=view.recent_activity,
            recent_runs=view.recent_runs,
        )
