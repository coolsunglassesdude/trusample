"""Database access for datasets. As in Project Brain, the service commits."""

import uuid
from collections.abc import Sequence

from sqlalchemy import delete, func, select, update
from sqlalchemy.orm import Session

from app.database.models import (
    ColumnMapping,
    Dataset,
    DatasetVersion,
    NamedDataset,
)


class DatasetRepository:
    def __init__(self, session: Session):
        self._session = session

    def add(self, dataset: Dataset) -> None:
        self._session.add(dataset)

    def get(self, project_id: uuid.UUID, dataset_id: uuid.UUID) -> Dataset | None:
        dataset = self._session.get(Dataset, dataset_id)
        return dataset if dataset and dataset.project_id == project_id else None

    def list(
        self, project_id: uuid.UUID, *, limit: int, offset: int
    ) -> tuple[Sequence[Dataset], int]:
        """Return one page, newest first, and the total number."""
        in_project = Dataset.project_id == project_id
        datasets = self._session.scalars(
            select(Dataset)
            .where(in_project)
            .order_by(Dataset.created_at.desc(), Dataset.id)
            .limit(limit)
            .offset(offset)
        ).all()
        total = self._session.scalar(
            select(func.count()).select_from(Dataset).where(in_project)
        )
        return datasets, total or 0

    def lock(self, dataset_id: uuid.UUID) -> None:
        """Make other mapping changes to this dataset wait until commit.

        A no-op UPDATE, because SQLite has no SELECT ... FOR UPDATE.
        """
        self._session.execute(
            update(Dataset)
            .where(Dataset.id == dataset_id)
            .values(header_row=Dataset.header_row)
            .execution_options(synchronize_session=False)
        )

    def mappings(self, dataset_id: uuid.UUID) -> Sequence[ColumnMapping]:
        return self._session.scalars(
            select(ColumnMapping)
            .where(ColumnMapping.dataset_id == dataset_id)
            .order_by(ColumnMapping.column_position)
        ).all()

    def replace_mappings(
        self, dataset_id: uuid.UUID, mappings: Sequence[ColumnMapping]
    ) -> None:
        self._session.execute(
            delete(ColumnMapping).where(ColumnMapping.dataset_id == dataset_id)
        )
        self._session.add_all(mappings)


class NamedDatasetRepository:
    def __init__(self, session: Session):
        self._session = session

    def add(self, *, name: str, **fields) -> NamedDataset:
        dataset = NamedDataset(
            **({"id": uuid.uuid4()} | fields), name=name, name_key=name.lower()
        )
        self._session.add(dataset)
        self._session.flush()  # its versions refer to it
        return dataset

    def is_taken(self, project_id: uuid.UUID, name: str) -> bool:
        """Upper and lower case make no difference."""
        found = select(NamedDataset.id).where(
            NamedDataset.project_id == project_id, NamedDataset.name_key == name.lower()
        )
        return self._session.scalar(found) is not None

    def free_name(self, project_id: uuid.UUID, base: str) -> str:
        """``base``, or "base (2)" if that is taken."""
        name, number = base, 1
        while self.is_taken(project_id, name):
            number += 1
            name = f"{base} ({number})"
        return name

    def latest_version(self, dataset_id: uuid.UUID) -> int:
        """0 if there is none yet."""
        numbers = select(func.max(DatasetVersion.version)).where(
            DatasetVersion.dataset_id == dataset_id
        )
        return self._session.scalar(numbers) or 0

    def lock_version(self, version_id: uuid.UUID) -> None:
        """Make other changes to a version wait, on SQLite as well."""
        self._session.execute(
            update(DatasetVersion)
            .where(DatasetVersion.id == version_id)
            .values(version=DatasetVersion.version)
            .execution_options(synchronize_session=False)
        )

    def dataset_of(self, table_id: uuid.UUID | None) -> uuid.UUID | None:
        """The named dataset that a table is a version of."""
        return self._session.scalar(
            select(DatasetVersion.dataset_id).where(DatasetVersion.table_id == table_id)
        )

    def previous_table(self, version: DatasetVersion) -> uuid.UUID | None:
        """The table of the closest earlier version that could be read."""
        return self._session.scalar(
            select(DatasetVersion.table_id)
            .where(
                DatasetVersion.dataset_id == version.dataset_id,
                DatasetVersion.version < version.version,
                DatasetVersion.table_id.is_not(None),
            )
            .order_by(DatasetVersion.version.desc())
            .limit(1)
        )
