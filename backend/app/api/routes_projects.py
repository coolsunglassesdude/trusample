"""Project endpoints. Everything else belongs to one project."""

from typing import Annotated

from fastapi import APIRouter, Query

from app.api.brain_schemas import ProjectCreate, ProjectList, ProjectSummary
from app.api.dependencies import CurrentUserId, ProjectDep

router = APIRouter(prefix="/api/projects", tags=["projects"])


@router.post("", status_code=201, response_model=ProjectSummary)
def create_project(user_id: CurrentUserId, projects: ProjectDep, body: ProjectCreate):
    """Create a project. Only its creator can open it."""
    return projects.create(name=body.name, user_id=user_id)


@router.get("", response_model=ProjectList)
def list_projects(
    user_id: CurrentUserId,
    projects: ProjectDep,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
    offset: Annotated[int, Query(ge=0, le=1_000_000)] = 0,
):
    """The projects that the user can open, newest first."""
    found, total = projects.list(user_id, limit=limit, offset=offset)
    return ProjectList(
        projects=[ProjectSummary.model_validate(project) for project in found],
        total=total,
    )
