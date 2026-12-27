"""Experiments within a project."""

import logging
import uuid
from collections.abc import Sequence

from sqlalchemy.orm import Session

from app.activity.log import record_activity
from app.database.brain_repositories import ExperimentRepository
from app.database.models import ActivityType, Experiment, utc_now
from app.database.repositories import ProjectRepository

logger = logging.getLogger(__name__)


class ExperimentService:
    """Callers must already have checked access to the project."""

    def __init__(self, session: Session):
        self._session = session
        self._experiments = ExperimentRepository(session)
        self._projects = ProjectRepository(session)

    def create(
        self, project_id: uuid.UUID, *, name: str, user_id: str, description: str = ""
    ) -> Experiment:
        now = utc_now()
        experiment = Experiment(
            project_id=project_id,
            name=name,
            description=description,
            created_by=user_id,
            created_at=now,
        )
        self._experiments.add(experiment)
        self._projects.get(project_id).changed_at = now
        record_activity(
            self._session,
            project_id,
            ActivityType.EXPERIMENT_ADDED,
            subject=name,
            user_id=user_id,
            occurred_at=now,
        )
        self._session.commit()
        logger.info("Experiment created project=%s id=%s", project_id, experiment.id)
        return experiment

    def list(self, project_id: uuid.UUID) -> Sequence[Experiment]:
        return self._experiments.list(project_id)
