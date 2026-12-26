"""Database access for datasets. As in Project Brain, the service commits."""

import uuid
from collections.abc import Sequence

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.database.models import Dataset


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
