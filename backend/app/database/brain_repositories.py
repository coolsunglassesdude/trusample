"""Database access for Project Brain.

Unlike ``FileRepository``, these never commit: the calling service does, so that
changes to several rows succeed or fail together.
"""

import uuid
from collections.abc import Iterable, Sequence

from sqlalchemy import func, select, update
from sqlalchemy.orm import Session, aliased

from app.database.models import (
    Experiment,
    MethodologyRequirement,
    MethodologyStatus,
    MethodologyVersion,
    ProjectFile,
)


class ExperimentRepository:
    def __init__(self, session: Session):
        self._session = session

    def add(self, experiment: Experiment) -> None:
        self._session.add(experiment)

    def get(self, project_id: uuid.UUID, experiment_id: uuid.UUID) -> Experiment | None:
        experiment = self._session.get(Experiment, experiment_id)
        return experiment if experiment and experiment.project_id == project_id else None

    def list(self, project_id: uuid.UUID) -> Sequence[Experiment]:
        return self._session.scalars(
            select(Experiment)
            .where(Experiment.project_id == project_id)
            .order_by(Experiment.created_at, Experiment.id)
        ).all()


class MethodologyRepository:
    def __init__(self, session: Session):
        self._session = session

    def list_versions(self, experiment_id: uuid.UUID) -> Sequence[MethodologyVersion]:
        return self._session.scalars(
            select(MethodologyVersion)
            .where(MethodologyVersion.experiment_id == experiment_id)
            .order_by(MethodologyVersion.version.desc())
        ).all()

    def get_version(
        self, experiment_id: uuid.UUID, number: int
    ) -> MethodologyVersion | None:
        return self._session.scalar(
            select(MethodologyVersion).where(
                MethodologyVersion.experiment_id == experiment_id,
                MethodologyVersion.version == number,
            )
        )

    def get_active(self, experiment_id: uuid.UUID) -> MethodologyVersion | None:
        return self._session.scalar(
            select(MethodologyVersion).where(
                MethodologyVersion.experiment_id == experiment_id,
                MethodologyVersion.status == MethodologyStatus.ACTIVE,
            )
        )

    def latest_number(self, experiment_id: uuid.UUID) -> int:
        return (
            self._session.scalar(
                select(func.max(MethodologyVersion.version)).where(
                    MethodologyVersion.experiment_id == experiment_id
                )
            )
            or 0
        )

    def lock_draft(self, version_id: uuid.UUID) -> bool:
        """Lock a version until commit; return False if it is not a draft.

        A no-op UPDATE is used because, unlike SELECT ... FOR UPDATE, it also
        locks on SQLite. It stops an edit slipping in during activation.
        """
        result = self._session.execute(
            update(MethodologyVersion)
            .where(
                MethodologyVersion.id == version_id,
                MethodologyVersion.status == MethodologyStatus.DRAFT,
            )
            .values(status=MethodologyStatus.DRAFT)
            .execution_options(synchronize_session=False)
        )
        return result.rowcount == 1

    def add(self, item: MethodologyVersion | MethodologyRequirement) -> None:
        self._session.add(item)
        self._session.flush()

    def get_requirement(
        self, version_id: uuid.UUID, requirement_id: uuid.UUID
    ) -> MethodologyRequirement | None:
        requirement = self._session.get(MethodologyRequirement, requirement_id)
        if requirement and requirement.methodology_version_id == version_id:
            return requirement
        return None

    def list_requirements(
        self, version_id: uuid.UUID
    ) -> Sequence[MethodologyRequirement]:
        return self._session.scalars(
            select(MethodologyRequirement)
            .where(MethodologyRequirement.methodology_version_id == version_id)
            .order_by(MethodologyRequirement.created_at, MethodologyRequirement.id)
        ).all()

    def delete_requirement(self, requirement: MethodologyRequirement) -> None:
        self._session.delete(requirement)

    def source_files(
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
