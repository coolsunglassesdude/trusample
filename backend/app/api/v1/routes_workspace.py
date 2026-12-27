"""What spans all of a user's projects: the dashboard and the activity list."""

import uuid
from typing import Annotated

from fastapi import APIRouter, Query

from app.api.dependencies import CurrentUserId, WorkspaceDep
from app.api.v1.project_schemas import ActivityPage, DashboardOverview
from app.database.models import ActivityType

router = APIRouter(tags=["v1 workspace"])


@router.get("/dashboard")
def get_dashboard(user_id: CurrentUserId, workspace: WorkspaceDep) -> DashboardOverview:
    return DashboardOverview.from_view(workspace.dashboard(user_id))


@router.get("/activity")
def list_activity(
    user_id: CurrentUserId,
    workspace: WorkspaceDep,
    page: Annotated[int, Query(ge=1, le=1_000_000)] = 1,
    page_size: Annotated[int, Query(alias="pageSize", ge=1, le=100)] = 15,
    project_id: Annotated[str | None, Query(alias="projectId")] = None,
    type: ActivityType | None = None,
) -> ActivityPage:
    """Newest first. A project that the user can't open simply has no events."""
    project = None
    if project_id is not None:
        # The frontend passes on whatever is in the page's address.
        try:
            project = uuid.UUID(project_id)
        except ValueError:
            return ActivityPage(items=[], total=0)
    events, total = workspace.activity(
        user_id, project_id=project, type=type, page=page, page_size=page_size
    )
    return ActivityPage(items=events, total=total)
