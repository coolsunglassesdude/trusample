"""Explanations by Claude: the frontend's ``ExplanationService``."""

import uuid

from fastapi import APIRouter

from app.api.dependencies import CurrentUserId, FindingExplanationDep, OwnProject
from app.api.v1.explanation_schemas import (
    ExplanationInput,
    FeedbackInput,
    RequestedExplanations,
    RunExplanations,
)

router = APIRouter(prefix="/projects/{project_id}", tags=["v1 explanations"])


@router.get("/validation-runs/{run_id}/explanations")
def get_explanations(
    project_id: OwnProject, run_id: str, explanations: FindingExplanationDep
) -> RunExplanations:
    """Only reads. Claude is never asked for anything here."""
    return RunExplanations.from_view(explanations.get(project_id, run_id))


@router.post("/validation-runs/{run_id}/explanations", status_code=202)
def generate_explanations(
    project_id: OwnProject,
    run_id: str,
    user_id: CurrentUserId,
    explanations: FindingExplanationDep,
    body: ExplanationInput,
) -> RequestedExplanations:
    """Costs money. Answers while Claude is still working."""
    view, left_out = explanations.request(
        project_id, run_id, body.finding_ids, user_id=user_id
    )
    return RequestedExplanations(
        **dict(RunExplanations.from_view(view)), left_out=left_out
    )


@router.put("/explanations/{explanation_id}/feedback")
def give_feedback(
    project_id: OwnProject,
    explanation_id: uuid.UUID,
    user_id: CurrentUserId,
    explanations: FindingExplanationDep,
    body: FeedbackInput,
) -> RunExplanations:
    """About one version. Changes neither the explanation nor the finding."""
    return RunExplanations.from_view(
        explanations.give_feedback(
            project_id, explanation_id, **dict(body), user_id=user_id
        )
    )
