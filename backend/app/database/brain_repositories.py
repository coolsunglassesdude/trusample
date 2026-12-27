"""Database access for Project Brain.

Unlike ``FileRepository``, these never commit: the calling service does, so that
changes to several rows succeed or fail together.
"""

import uuid
from collections.abc import Collection, Sequence

from sqlalchemy import func, or_, select, update
from sqlalchemy.orm import Session, defer

from app.database.models import (
    Experiment,
    MethodologyRequirement,
    MethodologyStatus,
    MethodologyVersion,
    ResearchItem,
)

PREVIEW_LENGTH = 200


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

    def list_active(self, project_id: uuid.UUID) -> Sequence[MethodologyVersion]:
        return self._session.scalars(
            select(MethodologyVersion)
            .join(Experiment, Experiment.id == MethodologyVersion.experiment_id)
            .where(
                Experiment.project_id == project_id,
                MethodologyVersion.status == MethodologyStatus.ACTIVE,
            )
        ).all()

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

    def requirements_by_id(
        self, ids: Collection[uuid.UUID]
    ) -> Sequence[MethodologyRequirement]:
        return self._session.scalars(
            select(MethodologyRequirement).where(MethodologyRequirement.id.in_(ids))
        ).all()

    def list_requirements(
        self, *version_ids: uuid.UUID
    ) -> Sequence[MethodologyRequirement]:
        return self._session.scalars(
            select(MethodologyRequirement)
            .where(MethodologyRequirement.methodology_version_id.in_(version_ids))
            .order_by(MethodologyRequirement.created_at, MethodologyRequirement.id)
        ).all()

    def delete_requirement(self, requirement: MethodologyRequirement) -> None:
        self._session.delete(requirement)


class ResearchRepository:
    def __init__(self, session: Session):
        self._session = session

    def add(self, item: ResearchItem) -> None:
        self._session.add(item)

    def get(self, project_id: uuid.UUID, item_id: uuid.UUID) -> ResearchItem | None:
        item = self._session.get(ResearchItem, item_id)
        return item if item and item.project_id == project_id else None

    def list(
        self, project_id: uuid.UUID, *, limit: int, offset: int
    ) -> tuple[list[tuple[ResearchItem, str | None]], int]:
        """Return one page of (item, start of its text), and the total number.

        The full text is not loaded, because it can be long.
        """
        in_project = ResearchItem.project_id == project_id
        rows = self._session.execute(
            select(ResearchItem, func.substr(ResearchItem.content, 1, PREVIEW_LENGTH))
            .options(defer(ResearchItem.content))
            .where(in_project)
            .order_by(ResearchItem.created_at.desc(), ResearchItem.id)
            .limit(limit)
            .offset(offset)
        )
        items = [(item, preview) for item, preview in rows]
        total = self._session.scalar(
            select(func.count()).select_from(ResearchItem).where(in_project)
        )
        return items, total or 0

    def for_experiment(
        self, project_id: uuid.UUID, experiment_id: uuid.UUID, *, limit: int
    ) -> Sequence[ResearchItem]:
        """The newest items about this experiment or the project as a whole."""
        return self._session.scalars(
            select(ResearchItem)
            .where(
                ResearchItem.project_id == project_id,
                or_(
                    ResearchItem.experiment_id == experiment_id,
                    ResearchItem.experiment_id.is_(None),
                ),
            )
            .order_by(ResearchItem.created_at.desc(), ResearchItem.id)
            .limit(limit)
        ).all()

    def delete(self, item: ResearchItem) -> None:
        self._session.delete(item)
