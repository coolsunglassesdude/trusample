"""Experiment endpoints."""

from fastapi import APIRouter

from app.api.brain_schemas import ExperimentCreate, ExperimentList, ExperimentRecord
from app.api.dependencies import CurrentUserId, ExperimentDep, ProjectAccess

router = APIRouter(prefix="/api/projects/{project_id}", tags=["experiments"])


@router.post("/experiments", status_code=201, response_model=ExperimentRecord)
def create_experiment(
    project_id: ProjectAccess,
    user_id: CurrentUserId,
    experiments: ExperimentDep,
    body: ExperimentCreate,
):
    return experiments.create(project_id, name=body.name, user_id=user_id)


@router.get("/experiments", response_model=ExperimentList)
def list_experiments(project_id: ProjectAccess, experiments: ExperimentDep):
    return ExperimentList(
        experiments=[
            ExperimentRecord.model_validate(item) for item in experiments.list(project_id)
        ]
    )
