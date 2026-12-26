"""Research context endpoints."""

import uuid
from typing import Annotated

from fastapi import APIRouter, Body, Query

from app.api.brain_schemas import (
    ResearchCreate,
    ResearchList,
    ResearchRecord,
    ResearchSummary,
    ResearchUpdate,
)
from app.api.dependencies import CurrentUserId, ProjectAccess, ResearchDep

router = APIRouter(prefix="/api/projects/{project_id}/research", tags=["research"])

# Shown as a drop-down in Swagger UI.
_EXAMPLES = {
    "written note": {
        "value": {
            "kind": "note",
            "title": "Greenhouse observation",
            "content": "Lamp 3 was replaced on day 12.",
        }
    },
    "uploaded file": {
        "value": {
            "kind": "research_data",
            "title": "Pilot measurements",
            "file_id": "paste-a-file-id-from-GET-files",
        }
    },
}


@router.post("", status_code=201, response_model=ResearchRecord)
def create_item(
    project_id: ProjectAccess,
    user_id: CurrentUserId,
    research: ResearchDep,
    body: Annotated[ResearchCreate, Body(openapi_examples=_EXAMPLES)],
):
    """Add written text, or a reference to an uploaded file."""
    return ResearchRecord.from_view(
        research.create(project_id, **body.model_dump(), user_id=user_id)
    )


@router.get("", response_model=ResearchList)
def list_items(
    project_id: ProjectAccess,
    research: ResearchDep,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
    offset: Annotated[int, Query(ge=0, le=1_000_000)] = 0,
):
    """List items, newest first, with a short preview of any text."""
    views, total = research.list(project_id, limit=limit, offset=offset)
    return ResearchList(
        items=[ResearchSummary.from_view(view) for view in views], total=total
    )


@router.get("/{item_id}", response_model=ResearchRecord)
def get_item(project_id: ProjectAccess, item_id: uuid.UUID, research: ResearchDep):
    return ResearchRecord.from_view(research.get(project_id, item_id))


@router.patch("/{item_id}", response_model=ResearchRecord)
def update_item(
    project_id: ProjectAccess,
    item_id: uuid.UUID,
    research: ResearchDep,
    body: ResearchUpdate,
):
    """Change only the fields sent. To swap text for a file, null the old one."""
    return ResearchRecord.from_view(
        research.update(project_id, item_id, body.model_dump(exclude_unset=True))
    )


@router.delete("/{item_id}", status_code=204)
def delete_item(
    project_id: ProjectAccess, item_id: uuid.UUID, research: ResearchDep
) -> None:
    """Delete the item. A referenced file is never deleted."""
    research.delete(project_id, item_id)
