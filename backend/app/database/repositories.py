"""Database access for projects and file records."""

import uuid
from collections.abc import Iterable, Sequence

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, aliased

from app.database.models import Project, ProjectFile, ProjectMember

_VERSION_ATTEMPTS = 5


class ProjectRepository:
    def __init__(self, session: Session):
        self._session = session

    def exists(self, project_id: uuid.UUID) -> bool:
        return self._session.get(Project, project_id) is not None

    def get(self, project_id: uuid.UUID) -> Project | None:
        return self._session.get(Project, project_id)

    def is_member(self, project_id: uuid.UUID, user_id: str) -> bool:
        return self._session.get(ProjectMember, (project_id, user_id)) is not None


class FileRepository:
    def __init__(self, session: Session):
        self._session = session

    def get(self, project_id: uuid.UUID, file_id: uuid.UUID) -> ProjectFile | None:
        record = self._session.get(ProjectFile, file_id)
        return record if record and record.project_id == project_id else None

    def list(
        self, project_id: uuid.UUID, *, limit: int, offset: int
    ) -> tuple[Sequence[ProjectFile], int]:
        """Return one page, newest first, and the total number of files."""
        in_project = ProjectFile.project_id == project_id
        records = self._session.scalars(
            select(ProjectFile)
            .where(in_project)
            .order_by(ProjectFile.uploaded_at.desc(), ProjectFile.id)
            .limit(limit)
            .offset(offset)
        ).all()
        total = self._session.scalar(
            select(func.count()).select_from(ProjectFile).where(in_project)
        )
        return records, total or 0

    def with_latest_versions(
        self, file_ids: Iterable[uuid.UUID]
    ) -> dict[uuid.UUID, tuple[ProjectFile, int]]:
        """Map each file ID to its record and the newest version that exists."""
        newer = aliased(ProjectFile)
        latest = (
            select(func.max(newer.version))
            .where(
                newer.project_id == ProjectFile.project_id,
                newer.lineage_key == ProjectFile.lineage_key,
            )
            .correlate(ProjectFile)
            .scalar_subquery()
        )
        rows = self._session.execute(
            select(ProjectFile, latest).where(ProjectFile.id.in_(set(file_ids)))
        )
        return {file.id: (file, newest) for file, newest in rows}

    def add_as_next_version(self, **fields) -> ProjectFile:
        """Insert a record, numbering it after any earlier versions.

        The unique constraint settles races between simultaneous uploads of the
        same file; the loser simply retries with the next number.
        """
        for attempt in range(1, _VERSION_ATTEMPTS + 1):
            latest = self._session.scalar(
                select(func.max(ProjectFile.version)).where(
                    ProjectFile.project_id == fields["project_id"],
                    ProjectFile.lineage_key == fields["lineage_key"],
                )
            )
            record = ProjectFile(**fields, version=(latest or 0) + 1)
            self._session.add(record)
            try:
                self._session.commit()
                return record
            except IntegrityError:
                self._session.rollback()
                if attempt == _VERSION_ATTEMPTS:
                    raise
        raise AssertionError("unreachable")

    def save(self, record: ProjectFile) -> None:
        self._session.add(record)
        self._session.commit()
