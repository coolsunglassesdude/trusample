"""Validation runs, findings and their review: the frontend's ``ValidationService``."""

import uuid

from fastapi import APIRouter, Depends

from app.api.dependencies import (
    CurrentUserId,
    DatasetRunDep,
    OwnProject,
    limit_reads,
)
from app.api.v1.params import MethodologyId, Version
from app.api.v1.validation_schemas import (
    AffectedRow,
    AffectedRows,
    ReviewInput,
    RunInput,
    RunResults,
    ValidationRunDetails,
    ValidationRunSummary,
    ValidationSetup,
)

router = APIRouter(prefix="/projects/{project_id}", tags=["v1 validation"])


@router.get("/datasets/{dataset_id}/versions/{version}/validation-setup")
def get_validation_setup(
    project_id: OwnProject,
    dataset_id: uuid.UUID,
    version: Version,
    runs: DatasetRunDep,
    methodology_id: MethodologyId = None,
) -> ValidationSetup:
    """What can be checked now, and why something can't."""
    return ValidationSetup.from_view(
        runs.setup(project_id, dataset_id, version, methodology_id)
    )


@router.get("/validation-runs")
def list_validation_runs(
    project_id: OwnProject, runs: DatasetRunDep
) -> list[ValidationRunSummary]:
    """The newest first, including runs that have not finished."""
    return [ValidationRunSummary.from_view(view) for view in runs.list(project_id)]


@router.post("/validation-runs", status_code=201)
def start_validation_run(
    project_id: OwnProject, user_id: CurrentUserId, runs: DatasetRunDep, body: RunInput
) -> ValidationRunDetails:
    """Answers once the run is saved. Its status shows when it has finished."""
    return ValidationRunDetails.from_view(
        runs.start(project_id, **dict(body), user_id=user_id)
    )


@router.get("/validation-runs/{run_id}")
def get_validation_run(
    project_id: OwnProject, run_id: str, runs: DatasetRunDep
) -> ValidationRunDetails:
    return ValidationRunDetails.from_view(runs.get(project_id, run_id))


@router.get("/validation-runs/{run_id}/results")
def get_validation_results(
    project_id: OwnProject, run_id: str, runs: DatasetRunDep
) -> RunResults:
    """There are no findings until the run has completed."""
    return RunResults.from_view(runs.results(project_id, run_id))


@router.get("/findings/{finding_id}/rows", dependencies=[Depends(limit_reads)])
def get_affected_rows(
    project_id: OwnProject, finding_id: str, runs: DatasetRunDep
) -> AffectedRows:
    """The first ones as they are in the uploaded file, with their numbers in it."""
    columns, rows = runs.affected_rows(project_id, finding_id)
    return AffectedRows(
        columns=columns,
        rows=[AffectedRow(number=number, values=values) for number, values in rows],
    )


@router.put("/findings/{finding_id}/review")
def set_review_status(
    project_id: OwnProject,
    finding_id: str,
    user_id: CurrentUserId,
    runs: DatasetRunDep,
    body: ReviewInput,
) -> RunResults:
    """Record what the researcher thinks. The finding itself never changes."""
    return RunResults.from_view(
        runs.set_review(project_id, finding_id, body.status, user_id=user_id)
    )
