"""A read-only overview of everything Project Brain knows about a project."""

import uuid
from collections.abc import Sequence
from dataclasses import dataclass

from sqlalchemy.orm import Session

from app.database.models import Experiment, Project
from app.database.repositories import ProjectRepository
from app.project_brain.errors import NotFoundError
from app.project_brain.experiments import ExperimentService
from app.project_brain.methodology import MethodologyService, MethodologyView
from app.project_brain.research import ResearchService, ResearchView

RESEARCH_LIMIT = 50


@dataclass(frozen=True)
class BrainOverview:
    project: Project
    experiments: Sequence[Experiment]
    methodologies: dict[uuid.UUID, MethodologyView]  # by experiment ID
    research: Sequence[ResearchView]
    research_total: int


class OverviewService:
    """Callers must already have checked access to the project."""

    def __init__(self, session: Session):
        self._projects = ProjectRepository(session)
        self._experiments = ExperimentService(session)
        self._methodology = MethodologyService(session)
        self._research = ResearchService(session)

    def get(self, project_id: uuid.UUID) -> BrainOverview:
        project = self._projects.get(project_id)
        if project is None:
            raise NotFoundError("project_not_found", "Project not found.")
        research, total = self._research.list(
            project_id, limit=RESEARCH_LIMIT, offset=0
        )
        return BrainOverview(
            project=project,
            experiments=self._experiments.list(project_id),
            methodologies=self._methodology.get_all_verified(project_id),
            research=research,
            research_total=total,
        )
