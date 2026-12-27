"""Projects and their experiments: the frontend's ``ProjectService``."""

from fastapi import APIRouter

from app.api.dependencies import (
    CurrentUserId,
    ExperimentDep,
    OwnProject,
    ProjectDeletionDep,
    ProjectDep,
    WorkspaceDep,
)
from app.api.v1.project_schemas import (
    ExperimentInput,
    ExperimentRecord,
    ProjectInput,
    ProjectOverviewRecord,
    ProjectRecord,
    ProjectSummary,
)

router = APIRouter(prefix="/projects", tags=["v1 projects"])


@router.get("")
def list_projects(user_id: CurrentUserId, workspace: WorkspaceDep) -> list[ProjectSummary]:
    """Every project that the user can open, the latest activity first."""
    return [ProjectSummary.from_view(view) for view in workspace.list_projects(user_id)]


@router.post("", status_code=201, response_model=ProjectRecord)
def create_project(user_id: CurrentUserId, projects: ProjectDep, body: ProjectInput):
    return projects.create(**dict(body), user_id=user_id)


@router.get("/{project_id}", response_model=ProjectRecord)
def get_project(project_id: OwnProject, projects: ProjectDep):
    return projects.get(project_id)


@router.put("/{project_id}", response_model=ProjectRecord)
def update_project(
    project_id: OwnProject,
    user_id: CurrentUserId,
    projects: ProjectDep,
    body: ProjectInput,
):
    return projects.update(project_id, **dict(body), user_id=user_id)


@router.delete("/{project_id}", status_code=204)
def delete_project(project_id: OwnProject, deletion: ProjectDeletionDep) -> None:
    """With everything in it, including its original files. This can't be undone."""
    deletion.delete(project_id)


@router.get("/{project_id}/overview")
def get_project_overview(
    project_id: OwnProject, workspace: WorkspaceDep
) -> ProjectOverviewRecord:
    return ProjectOverviewRecord.from_view(workspace.project_overview(project_id))


@router.get("/{project_id}/experiments", response_model=list[ExperimentRecord])
def list_experiments(project_id: OwnProject, experiments: ExperimentDep):
    """The oldest first."""
    return experiments.list(project_id)


@router.post(
    "/{project_id}/experiments", status_code=201, response_model=ExperimentRecord
)
def add_experiment(
    project_id: OwnProject,
    user_id: CurrentUserId,
    experiments: ExperimentDep,
    body: ExperimentInput,
):
    return experiments.create(project_id, **dict(body), user_id=user_id)
