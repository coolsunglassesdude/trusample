"""Creating projects, and listing the ones a user may open."""

import logging
import uuid
from collections.abc import Sequence

from sqlalchemy.orm import Session

from app.database.models import Project
from app.database.repositories import ProjectRepository

# Log IDs only: names may be sensitive.
logger = logging.getLogger(__name__)


class ProjectService:
    def __init__(self, session: Session):
        self._session = session
        self._projects = ProjectRepository(session)

    def create(self, *, name: str, user_id: str) -> Project:
        """Create a project that only its creator can open."""
        project = Project(id=uuid.uuid4(), name=name)
        self._projects.add(project, member_id=user_id)
        self._session.commit()
        logger.info("Project created id=%s", project.id)
        return project

    def list(
        self, user_id: str, *, limit: int, offset: int
    ) -> tuple[Sequence[Project], int]:
        return self._projects.list_for(user_id, limit=limit, offset=offset)
