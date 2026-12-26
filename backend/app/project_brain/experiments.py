"""Experiments within a project."""

import logging
import uuid
from collections.abc import Sequence

from sqlalchemy.orm import Session

from app.database.brain_repositories import ExperimentRepository
from app.database.models import Experiment

logger = logging.getLogger(__name__)


class ExperimentService:
    """Callers must already have checked access to the project."""

    def __init__(self, session: Session):
        self._session = session
        self._experiments = ExperimentRepository(session)

    def create(self, project_id: uuid.UUID, *, name: str, user_id: str) -> Experiment:
        experiment = Experiment(project_id=project_id, name=name, created_by=user_id)
        self._experiments.add(experiment)
        self._session.commit()
        logger.info("Experiment created project=%s id=%s", project_id, experiment.id)
        return experiment

    def list(self, project_id: uuid.UUID) -> Sequence[Experiment]:
        return self._experiments.list(project_id)
