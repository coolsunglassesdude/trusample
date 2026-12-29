"""Creating, changing and listing projects."""

import logging
import uuid
from collections.abc import Sequence

from sqlalchemy.orm import Session

from app.accounts.errors import NotSignedInError
from app.accounts.service import lock_account
from app.activity.log import record_activity
from app.database.models import (
    ActivityType,
    Project,
    ProjectStatus,
    ResearchCategory,
    utc_now,
)
from app.database.repositories import ProjectRepository
from app.project_brain.errors import NotFoundError
from app.usage import UsageLimits

# Log IDs only: names may be sensitive.
logger = logging.getLogger(__name__)


class ProjectService:
    def __init__(
        self, session: Session, usage: UsageLimits, *, needs_account: bool = True
    ):
        """``needs_account`` is False for the made-up users of local development."""
        self._session = session
        self._needs_account = needs_account
        self._usage = usage
        self._projects = ProjectRepository(session)

    def create(
        self,
        *,
        name: str,
        user_id: str,
        description: str = "",
        category: ResearchCategory = ResearchCategory.OTHER,
        status: ProjectStatus = ProjectStatus.ACTIVE,
    ) -> Project:
        """Create a project that only its creator can open."""
        # Nobody could open or delete it if the account was deleted meanwhile.
        if self._needs_account and not lock_account(self._session, uuid.UUID(user_id)):
            raise NotSignedInError("not_authenticated", "Sign-in is required.")
        project = Project(
            id=uuid.uuid4(),
            name=name,
            description=description,
            category=category,
            status=status,
            created_at=utc_now(),
        )
        self._projects.add(project, member_id=user_id)
        self._record(ActivityType.PROJECT_CREATED, project, user_id)
        self._usage.add_project(user_id)
        self._session.commit()
        logger.info("Project created id=%s", project.id)
        return project

    def get(self, project_id: uuid.UUID) -> Project:
        """The caller must already have checked access to the project."""
        project = self._projects.get(project_id)
        if project is None:
            raise NotFoundError("project_not_found", "This project does not exist.")
        return project

    def update(
        self,
        project_id: uuid.UUID,
        *,
        name: str,
        description: str,
        category: ResearchCategory,
        status: ProjectStatus,
        user_id: str,
    ) -> Project:
        """The caller must already have checked access to the project."""
        project = self.get(project_id)
        project.name = name
        project.description = description
        project.category = category
        project.status = status
        project.changed_at = utc_now()
        self._record(ActivityType.PROJECT_UPDATED, project, user_id)
        self._session.commit()
        logger.info("Project updated id=%s", project.id)
        return project

    def list(
        self, user_id: str, *, limit: int, offset: int
    ) -> tuple[Sequence[Project], int]:
        return self._projects.list_for(user_id, limit=limit, offset=offset)

    def _record(self, type: ActivityType, project: Project, user_id: str) -> None:
        record_activity(
            self._session,
            project.id,
            type,
            subject=project.name,
            user_id=user_id,
            occurred_at=project.updated_at,
        )
