"""Validation run and issue endpoints."""

import uuid
from typing import Annotated

from fastapi import APIRouter, Query

from app.api.dependencies import (
    CurrentUserId,
    ExplanationDep,
    IssueReportDep,
    ProjectAccess,
    ValidationDep,
)
from app.api.explanation_schemas import ExplanationList
from app.api.issue_schemas import IssueReportRecord
from app.api.validation_schemas import IssueList, IssueRecord, RunList, RunRecord
from app.database.models import RunTrigger

router = APIRouter(prefix="/api/projects/{project_id}", tags=["validation"])

Limit = Annotated[int, Query(ge=1, le=200)]
Offset = Annotated[int, Query(ge=0, le=1_000_000)]


@router.post(
    "/datasets/{dataset_id}/validation-runs", status_code=201, response_model=RunRecord
)
def start_run(
    project_id: ProjectAccess,
    dataset_id: uuid.UUID,
    user_id: CurrentUserId,
    validation: ValidationDep,
):
    """Check the dataset again. Earlier runs are kept."""
    return RunRecord.from_view(
        validation.run(
            project_id, dataset_id, trigger=RunTrigger.MANUAL, user_id=user_id
        )
    )


@router.get("/datasets/{dataset_id}/validation-runs", response_model=RunList)
def list_runs(
    project_id: ProjectAccess,
    dataset_id: uuid.UUID,
    validation: ValidationDep,
    limit: Limit = 50,
    offset: Offset = 0,
):
    """Every run of the dataset, newest first."""
    views, total = validation.list_runs(
        project_id, dataset_id, limit=limit, offset=offset
    )
    return RunList(runs=[RunRecord.from_view(view) for view in views], total=total)


@router.get("/validation-runs/{run_id}", response_model=RunRecord)
def get_run(project_id: ProjectAccess, run_id: uuid.UUID, validation: ValidationDep):
    """The status and summary, including which checks could not run."""
    return RunRecord.from_view(validation.get_run(project_id, run_id))


@router.get("/validation-runs/{run_id}/report", response_model=IssueReportRecord)
def get_report(
    project_id: ProjectAccess,
    run_id: uuid.UUID,
    reports: IssueReportDep,
    limit: Limit = 50,
    offset: Offset = 0,
):
    """The findings of a completed run as one list, with true duplicates merged."""
    return IssueReportRecord.from_report(
        reports.get(project_id, run_id), limit=limit, offset=offset
    )


@router.post("/validation-runs/{run_id}/explain", response_model=ExplanationList)
def explain(
    project_id: ProjectAccess,
    run_id: uuid.UUID,
    user_id: CurrentUserId,
    explanations: ExplanationDep,
    limit: Limit = 50,
    offset: Offset = 0,
):
    """Ask Claude to explain up to 10 more issues, most severe first.

    Repeat this until no issue is ``not_requested``. It also retries failed ones, and
    never repeats completed ones. ``limit`` and ``offset`` only affect the response.
    """
    return ExplanationList.from_view(
        explanations.explain(project_id, run_id, user_id=user_id),
        limit=limit,
        offset=offset,
    )


@router.get("/validation-runs/{run_id}/explanations", response_model=ExplanationList)
def get_explanations(
    project_id: ProjectAccess,
    run_id: uuid.UUID,
    explanations: ExplanationDep,
    limit: Limit = 50,
    offset: Offset = 0,
):
    """Every issue of the report, with its explanation where there is one."""
    return ExplanationList.from_view(
        explanations.get(project_id, run_id), limit=limit, offset=offset
    )


@router.get("/validation-runs/{run_id}/issues", response_model=IssueList)
def list_issues(
    project_id: ProjectAccess,
    run_id: uuid.UUID,
    validation: ValidationDep,
    limit: Limit = 50,
    offset: Offset = 0,
):
    """The findings, most severe first, with up to 100 affected rows each."""
    views, total = validation.list_issues(
        project_id, run_id, limit=limit, offset=offset
    )
    return IssueList(
        issues=[IssueRecord.from_view(view) for view in views], total=total
    )


@router.get("/validation-runs/{run_id}/issues/{issue_id}", response_model=IssueRecord)
def get_issue(
    project_id: ProjectAccess,
    run_id: uuid.UUID,
    issue_id: uuid.UUID,
    validation: ValidationDep,
):
    """One finding with every affected row."""
    return IssueRecord.from_view(
        validation.get_issue(project_id, run_id, issue_id), all_rows=True
    )
