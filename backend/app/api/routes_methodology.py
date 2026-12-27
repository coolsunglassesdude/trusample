"""Experimental methodology endpoints."""

import uuid
from typing import Annotated

from fastapi import APIRouter, Body, Depends, Path

from app.api.brain_schemas import (
    MethodologyDetail,
    MethodologyVersionList,
    MethodologyVersionRecord,
    RequirementCreate,
    RequirementRecord,
    RequirementUpdate,
    ReviewRequest,
    SuggestionRequest,
    SuggestionResponse,
)
from app.api.dependencies import CurrentUserId, MethodologyDep, ProjectAccess
from app.database.models import ReviewStatus
from app.project_brain.methodology import VersionRef

router = APIRouter(
    prefix="/api/projects/{project_id}/experiments/{experiment_id}/methodology",
    tags=["methodology"],
)

_EXAMPLE_VALUES = {
    "sample_size": {"count": 30, "group": None},
    "variable": {"name": "Plant height", "unit": "cm", "required": True},
    "measurement_interval": {
        "variable": "Plant height",
        "every": 24,
        "unit": "hour",
        "tolerance": 1,
    },
    "duration": {"amount": 6, "unit": "week"},
    "group": {"name": "Control"},
    "expected_range": {"variable": "Plant height", "min": 0, "max": 200, "unit": "cm"},
}
# Shown as a drop-down in Swagger UI.
_EXAMPLES = {
    kind: {"value": {"kind": kind, "value": value}}
    for kind, value in _EXAMPLE_VALUES.items()
}


def _version_ref(
    project_id: ProjectAccess,
    experiment_id: uuid.UUID,
    version: Annotated[int, Path(ge=1, le=1_000_000)],
) -> VersionRef:
    return VersionRef(project_id, experiment_id, version)


Version = Annotated[VersionRef, Depends(_version_ref)]


@router.get("", response_model=MethodologyDetail)
def get_active_methodology(
    project_id: ProjectAccess, experiment_id: uuid.UUID, methodology: MethodologyDep
):
    """The active version, with verified requirements only."""
    return MethodologyDetail.from_view(
        methodology.get_verified(project_id, experiment_id)
    )


@router.post("/versions", status_code=201, response_model=MethodologyDetail)
def create_draft(
    project_id: ProjectAccess,
    experiment_id: uuid.UUID,
    user_id: CurrentUserId,
    methodology: MethodologyDep,
):
    """Start a draft, copied from the active version if there is one."""
    return MethodologyDetail.from_view(
        methodology.create_draft(project_id, experiment_id, user_id=user_id)
    )


@router.get("/versions", response_model=MethodologyVersionList)
def list_versions(
    project_id: ProjectAccess, experiment_id: uuid.UUID, methodology: MethodologyDep
):
    versions = methodology.list_versions(project_id, experiment_id)
    return MethodologyVersionList(
        versions=[MethodologyVersionRecord.model_validate(v) for v in versions]
    )


@router.get("/versions/{version}", response_model=MethodologyDetail)
def get_version(ref: Version, methodology: MethodologyDep):
    """Any version, including suggested and rejected requirements."""
    return MethodologyDetail.from_view(methodology.get_version(ref))


@router.post(
    "/versions/{version}/requirements",
    status_code=201,
    response_model=RequirementRecord,
)
def add_requirement(
    ref: Version,
    user_id: CurrentUserId,
    methodology: MethodologyDep,
    body: Annotated[RequirementCreate, Body(openapi_examples=_EXAMPLES)],
):
    """Add to a draft. Manual entries are verified; extracted ones need review."""
    return RequirementRecord.from_view(
        methodology.add_requirement(ref, **body.model_dump(), user_id=user_id)
    )


@router.post(
    "/versions/{version}/suggestions",
    status_code=201,
    response_model=SuggestionResponse,
)
def suggest_requirements(
    ref: Version,
    user_id: CurrentUserId,
    methodology: MethodologyDep,
    body: SuggestionRequest,
):
    """Look for requirements in an uploaded document and add them to a draft.

    Each one is only a suggestion until a researcher verifies it. Fixed rules are
    used, so some requirements will be missed and some suggestions will be wrong.
    """
    return SuggestionResponse.from_result(
        methodology.suggest_requirements(ref, body.source_file_id, user_id=user_id)
    )


@router.patch(
    "/versions/{version}/requirements/{requirement_id}",
    response_model=RequirementRecord,
)
def update_requirement(
    ref: Version,
    requirement_id: uuid.UUID,
    user_id: CurrentUserId,
    methodology: MethodologyDep,
    body: RequirementUpdate,
):
    """Edit a draft requirement. Editing an extracted one resets its review."""
    return RequirementRecord.from_view(
        methodology.update_requirement(
            ref, requirement_id, body.model_dump(exclude_unset=True), user_id=user_id
        )
    )


@router.delete("/versions/{version}/requirements/{requirement_id}", status_code=204)
def delete_requirement(
    ref: Version, requirement_id: uuid.UUID, methodology: MethodologyDep
) -> None:
    methodology.delete_requirement(ref, requirement_id)


@router.post(
    "/versions/{version}/requirements/{requirement_id}/review",
    response_model=RequirementRecord,
)
def review_requirement(
    ref: Version,
    requirement_id: uuid.UUID,
    user_id: CurrentUserId,
    methodology: MethodologyDep,
    body: ReviewRequest,
):
    return RequirementRecord.from_view(
        methodology.review_requirement(
            ref, requirement_id, ReviewStatus(body.decision), user_id=user_id
        )
    )


@router.post("/versions/{version}/activate", response_model=MethodologyDetail)
def activate_version(ref: Version, user_id: CurrentUserId, methodology: MethodologyDep):
    """Make a draft active. The previous active version is archived."""
    return MethodologyDetail.from_view(methodology.activate(ref, user_id=user_id))
