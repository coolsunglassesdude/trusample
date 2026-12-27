"""Read-only Project Brain overview."""

from fastapi import APIRouter

from app.api.brain_schemas import BrainRecord
from app.api.dependencies import OverviewDep, ProjectAccess

router = APIRouter(prefix="/api/projects/{project_id}", tags=["brain"])


@router.get("/brain", response_model=BrainRecord)
def get_brain(project_id: ProjectAccess, overview: OverviewDep):
    """Project, experiments with their active methodology, and newest research."""
    return BrainRecord.from_overview(overview.get(project_id))
