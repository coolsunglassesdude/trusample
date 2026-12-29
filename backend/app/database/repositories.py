"""Database access for projects and file records."""

import uuid
from collections.abc import Callable, Iterable, Sequence

from sqlalchemy import delete, func, insert, select
from sqlalchemy.exc import IntegrityError, OperationalError
from sqlalchemy.orm import Session, aliased

from app.database.busy import is_deadlock
from app.database.models import (
    DocumentPassage,
    Project,
    ProjectFile,
    ProjectMember,
)

_VERSION_ATTEMPTS = 5


class ProjectRepository:
    def __init__(self, session: Session):
        self._session = session

    def exists(self, project_id: uuid.UUID) -> bool:
        return self._session.get(Project, project_id) is not None

    def get(self, project_id: uuid.UUID) -> Project | None:
        return self._session.get(Project, project_id)

    def add(self, project: Project, *, member_id: str) -> None:
        self._session.add(project)
        self._session.flush()  # the membership refers to it
        self._session.add(ProjectMember(project_id=project.id, user_id=member_id))

    def list_for(
        self, user_id: str, *, limit: int, offset: int
    ) -> tuple[Sequence[Project], int]:
        """Return one page of the user's projects, newest first, and the total."""
        is_member = Project.id.in_(
            select(ProjectMember.project_id).where(ProjectMember.user_id == user_id)
        )
        projects = self._session.scalars(
            select(Project)
            .where(is_member)
            .order_by(Project.created_at.desc(), Project.id)
            .limit(limit)
            .offset(offset)
        ).all()
        total = self._session.scalar(
            select(func.count()).select_from(Project).where(is_member)
        )
        return projects, total or 0

    def is_member(self, project_id: uuid.UUID, user_id: str) -> bool:
        return self._session.get(ProjectMember, (project_id, user_id)) is not None


class FileRepository:
    def __init__(self, session: Session):
        self._session = session

    @property
    def session(self) -> Session:
        return self._session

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

    def add_as_next_version(
        self, *, also: Callable[[ProjectFile], None] | None = None, **fields
    ) -> ProjectFile:
        """Insert a record, numbering it after any earlier versions.

        ``also`` adds what must be saved together with it, or not at all. It may be
        called again, for the next attempt.

        The unique constraint settles races between simultaneous uploads of the
        same file; the loser simply retries with the next number. It also retries if
        the database undid it, because the project was being deleted meanwhile.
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
                if also:
                    self._session.flush()  # what is added may refer to the record
                    also(record)
                self._session.commit()
                return record
            except (IntegrityError, OperationalError) as error:
                self._session.rollback()
                can_retry = isinstance(error, IntegrityError) or is_deadlock(error)
                if attempt == _VERSION_ATTEMPTS or not can_retry:
                    raise
            except Exception:  # raised by ``also``
                self._session.rollback()
                raise
        raise AssertionError("unreachable")

    def save(self, record: ProjectFile) -> None:
        self._session.add(record)
        self._session.commit()

    def save_with_passages(
        self, record: ProjectFile, passages: Sequence[dict]
    ) -> None:
        """Save the record and replace its passages, all together or not at all."""
        try:
            self._session.add(record)
            self._session.execute(
                delete(DocumentPassage).where(DocumentPassage.file_id == record.id)
            )
            if passages:
                self._session.execute(
                    insert(DocumentPassage),
                    [
                        {
                            "id": uuid.uuid4(),
                            "file_id": record.id,
                            "file_version": record.version,
                            "position": position,
                            **passage,
                        }
                        for position, passage in enumerate(passages, start=1)
                    ],
                )
            self._session.commit()
        except Exception:
            self._session.rollback()
            raise

    def passages(
        self, file_id: uuid.UUID, *, limit: int, offset: int
    ) -> tuple[Sequence[DocumentPassage], int]:
        """Return some passages in document order, and the total number."""
        in_file = DocumentPassage.file_id == file_id
        found = self._session.scalars(
            select(DocumentPassage)
            .where(in_file)
            .order_by(DocumentPassage.position)
            .limit(limit)
            .offset(offset)
        ).all()
        total = self._session.scalar(
            select(func.count()).select_from(DocumentPassage).where(in_file)
        )
        return found, total or 0

    def all_passages(self, file_id: uuid.UUID) -> Sequence[DocumentPassage]:
        return self._session.scalars(
            select(DocumentPassage)
            .where(DocumentPassage.file_id == file_id)
            .order_by(DocumentPassage.position)
        ).all()

    def ids_of_type(self, file_types: Iterable[str]) -> Sequence[uuid.UUID]:
        """Files of these types in every project. For maintenance commands only."""
        return self._session.scalars(
            select(ProjectFile.id)
            .where(ProjectFile.file_type.in_(set(file_types)))
            .order_by(ProjectFile.uploaded_at, ProjectFile.id)
        ).all()
