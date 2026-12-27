"""Research context: notes, background, documents and additional data.

Future semantic retrieval can build on this without changing it: every item has a
stable ID, belongs to one project, and names either its text or an exact, immutable
file version to index.
"""

import logging
import re
import uuid
from collections.abc import Sequence
from dataclasses import dataclass

from sqlalchemy.orm import Session

from app.database.brain_repositories import (
    PREVIEW_LENGTH,
    ExperimentRepository,
    ResearchRepository,
)
from app.database.models import ProjectFile, ResearchItem, ResearchKind, utc_now
from app.database.repositories import FileRepository
from app.project_brain.errors import InvalidError, NotFoundError
from app.project_brain.transactions import transaction

# Log IDs only: titles and content may be sensitive research information.
logger = logging.getLogger(__name__)

MAX_CONTENT_LENGTH = 200_000
# NUL and unpaired surrogates, which databases may refuse.
_UNSTORABLE = re.compile(r"[\x00\ud800-\udfff]")
_CONFLICT = ("edit_conflict", "The item changed at the same time. Try again.")


@dataclass(frozen=True)
class ResearchView:
    item: ResearchItem
    preview: str | None
    file: ProjectFile | None
    latest_file_version: int | None


class ResearchService:
    """Callers must already have checked access to the project."""

    def __init__(self, session: Session):
        self._session = session
        self._research = ResearchRepository(session)
        self._experiments = ExperimentRepository(session)
        self._files = FileRepository(session)

    def list(
        self, project_id: uuid.UUID, *, limit: int, offset: int
    ) -> tuple[Sequence[ResearchView], int]:
        items, total = self._research.list(project_id, limit=limit, offset=offset)
        return self._views(items), total

    def get(self, project_id: uuid.UUID, item_id: uuid.UUID) -> ResearchView:
        return self._view(self._require(project_id, item_id))

    def create(
        self,
        project_id: uuid.UUID,
        *,
        kind: ResearchKind,
        title: str,
        content: str | None,
        file_id: uuid.UUID | None,
        experiment_id: uuid.UUID | None,
        user_id: str,
    ) -> ResearchView:
        now = utc_now()
        with transaction(self._session, *_CONFLICT):
            file_version = self._check_source(project_id, content, file_id)
            self._check_experiment(project_id, experiment_id)
            item = ResearchItem(
                project_id=project_id,
                experiment_id=experiment_id,
                kind=kind,
                title=title,
                content=content,
                file_id=file_id,
                file_version=file_version,
                created_by=user_id,
                created_at=now,
                updated_at=now,
            )
            self._research.add(item)
        logger.info("Research item created project=%s id=%s", project_id, item.id)
        return self._view(item)

    def update(
        self, project_id: uuid.UUID, item_id: uuid.UUID, changes: dict
    ) -> ResearchView:
        if not changes:
            raise InvalidError("no_changes", "Provide at least one field to change.")
        with transaction(self._session, *_CONFLICT):
            item = self._require(project_id, item_id)
            # Check the combined result before assigning any of it.
            if "content" in changes or "file_id" in changes:
                changes = changes | {
                    "file_version": self._check_source(
                        project_id,
                        changes.get("content", item.content),
                        changes.get("file_id", item.file_id),
                    )
                }
            self._check_experiment(project_id, changes.get("experiment_id"))
            for field, value in changes.items():
                setattr(item, field, value)
            item.updated_at = utc_now()
        return self._view(item)

    def delete(self, project_id: uuid.UUID, item_id: uuid.UUID) -> None:
        """Delete the item only. A referenced file is never touched."""
        with transaction(self._session, *_CONFLICT):
            self._research.delete(self._require(project_id, item_id))
        logger.info("Research item deleted project=%s id=%s", project_id, item_id)

    def _check_source(
        self, project_id: uuid.UUID, content: str | None, file_id: uuid.UUID | None
    ) -> int | None:
        """Require exactly one of text or file; return the file's version."""
        if (content is None) == (file_id is None):
            raise InvalidError(
                "text_or_file_required",
                "Provide either written content or a file reference, not both.",
            )
        if content is not None:
            if not content.strip():
                raise InvalidError("invalid_content", "The content is empty.")
            if len(content) > MAX_CONTENT_LENGTH:
                raise InvalidError(
                    "invalid_content",
                    f"The content exceeds {MAX_CONTENT_LENGTH} characters.",
                )
            if _UNSTORABLE.search(content):
                raise InvalidError(
                    "invalid_content", "The content has characters that can't be stored."
                )
            return None
        file = self._files.get(project_id, file_id)
        if file is None:
            # Same answer for "missing" and "in another project".
            raise InvalidError("file_not_found", "The file is not in this project.")
        return file.version

    def _check_experiment(
        self, project_id: uuid.UUID, experiment_id: uuid.UUID | None
    ) -> None:
        if experiment_id and self._experiments.get(project_id, experiment_id) is None:
            raise InvalidError(
                "experiment_not_found", "The experiment is not in this project."
            )

    def _require(self, project_id: uuid.UUID, item_id: uuid.UUID) -> ResearchItem:
        item = self._research.get(project_id, item_id)
        if item is None:
            raise NotFoundError("research_item_not_found", "Research item not found.")
        return item

    def _view(self, item: ResearchItem) -> ResearchView:
        preview = item.content[:PREVIEW_LENGTH] if item.content else None
        return self._views([(item, preview)])[0]

    def _views(
        self, items: Sequence[tuple[ResearchItem, str | None]]
    ) -> Sequence[ResearchView]:
        files = self._files.with_latest_versions(
            item.file_id for item, _ in items if item.file_id
        )
        return [
            ResearchView(item, preview, *files.get(item.file_id, (None, None)))
            for item, preview in items
        ]
