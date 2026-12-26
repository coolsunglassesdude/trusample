"""Database access for datasets. As in Project Brain, the service commits."""

import uuid
from collections.abc import Sequence

from sqlalchemy import delete, func, select, update
from sqlalchemy.orm import Session

from app.database.models import ColumnMapping, Dataset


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
