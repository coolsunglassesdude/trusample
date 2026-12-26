"""Registers uploaded files as research datasets and inspects them."""

import datetime as dt
import logging
import uuid
from collections.abc import Iterator, Sequence
from contextlib import contextmanager
from dataclasses import dataclass
from typing import Any

from sqlalchemy.orm import Session

from app.config import Settings
from app.database.brain_repositories import ExperimentRepository
from app.database.dataset_repositories import DatasetRepository
from app.database.models import Dataset, ProjectFile
from app.database.repositories import FileRepository
from app.dataset.inspection import Inspection, inspect_table
from app.dataset.reading import (
    DATASET_FILE_TYPES,
    FORMULA_WITHOUT_RESULT,
    Table,
    is_blank,
    open_table,
)
from app.ingestion.errors import ParseError
from app.ingestion.storage import OriginalStorage
from app.project_brain.errors import BrainError, InvalidError, NotFoundError
from app.project_brain.transactions import transaction

# Log IDs and exception types only: names and values may be sensitive.
logger = logging.getLogger(__name__)

PREVIEW_TEXT_LENGTH = 500


@dataclass(frozen=True)
class DatasetView:
    dataset: Dataset
    file: ProjectFile
    latest_file_version: int


@dataclass(frozen=True)
class Preview:
    columns: list[str | None]
    rows: list[tuple[int, list[Any]]]
    has_shortened_text: bool


class DatasetService:
    """Callers must already have checked access to the project."""

    def __init__(self, session: Session, storage: OriginalStorage, settings: Settings):
        self._session = session
        self._storage = storage
        self._max_cells = settings.max_dataset_cells
        self._datasets = DatasetRepository(session)
        self._experiments = ExperimentRepository(session)
        self._files = FileRepository(session)

    def register(
        self,
        project_id: uuid.UUID,
        *,
        experiment_id: uuid.UUID,
        file_id: uuid.UUID,
        sheet_name: str | None,
        header_row: int,
        replaces_dataset_id: uuid.UUID | None,
        user_id: str,
    ) -> DatasetView:
        """Inspect a file and record it as a dataset. Saves nothing on failure."""
        if self._experiments.get(project_id, experiment_id) is None:
            raise InvalidError(
                "experiment_not_found", "The experiment is not in this project."
            )
        file = self._files.get(project_id, file_id)
        if file is None:
            raise InvalidError("file_not_found", "The file is not in this project.")
        if file.file_type not in DATASET_FILE_TYPES:
            raise InvalidError(
                "unsupported_dataset_file", "Only CSV and Excel files can be datasets."
            )
        if replaces_dataset_id:
            replaced = self._datasets.get(project_id, replaces_dataset_id)
            if replaced is None or replaced.experiment_id != experiment_id:
                raise InvalidError(
                    "replaced_dataset_not_found",
                    "The dataset being replaced is not in this experiment.",
                )

        with self._open(file, sheet_name, header_row) as table:
            inspection = inspect_table(table, max_cells=self._max_cells)
            sheet_name = table.sheet_name

        dataset = Dataset(
            project_id=project_id,
            experiment_id=experiment_id,
            file_id=file.id,
            file_version=file.version,
            sheet_name=sheet_name,
            header_row=header_row,
            replaces_dataset_id=replaces_dataset_id,
            inspection=inspection.model_dump(mode="json"),
            created_by=user_id,
        )
        with transaction(
            self._session, "edit_conflict", "Something changed meanwhile. Try again."
        ):
            self._datasets.add(dataset)
        logger.info("Dataset registered project=%s id=%s", project_id, dataset.id)
        return self._views([dataset])[0]

    def list(
        self, project_id: uuid.UUID, *, limit: int, offset: int
    ) -> tuple[Sequence[DatasetView], int]:
        datasets, total = self._datasets.list(project_id, limit=limit, offset=offset)
        return self._views(datasets), total

    def get(self, project_id: uuid.UUID, dataset_id: uuid.UUID) -> DatasetView:
        return self._views([self._require(project_id, dataset_id)])[0]

    def preview(
        self, project_id: uuid.UUID, dataset_id: uuid.UUID, *, limit: int
    ) -> Preview:
        """Read the first rows that contain data, straight from the original."""
        dataset = self._require(project_id, dataset_id)
        columns = Inspection.model_validate(dataset.inspection).columns
        file = self._files.get(project_id, dataset.file_id)
        rows = []
        shortened = False
        with self._open(file, dataset.sheet_name, dataset.header_row) as table:
            for number, row in table.rows:
                if all(is_blank(value) for value in row):
                    continue
                values = [_displayable(value) for value in row[: len(columns)]]
                values += [None] * (len(columns) - len(values))
                for index, value in enumerate(values):
                    if isinstance(value, str) and len(value) > PREVIEW_TEXT_LENGTH:
                        values[index] = value[:PREVIEW_TEXT_LENGTH]
                        shortened = True
                rows.append((number, values))
                if len(rows) == limit:
                    break
        return Preview([column.name for column in columns], rows, shortened)

    @contextmanager
    def _open(
        self, file: ProjectFile, sheet_name: str | None, header_row: int
    ) -> Iterator[Table]:
        try:
            with (
                self._storage.open(file.storage_key) as original,
                open_table(
                    original,
                    file.file_type,
                    sheet_name=sheet_name,
                    header_row=header_row,
                ) as table,
            ):
                yield table
        except BrainError:
            raise
        except Exception as error:  # malformed input can raise almost anything
            logger.warning(
                "Reading failed file=%s error=%s", file.id, type(error).__name__
            )
            message = (
                str(error)
                if isinstance(error, ParseError)
                else "The file could not be read. It may be damaged."
            )
            raise InvalidError("file_unreadable", message) from error

    def _require(self, project_id: uuid.UUID, dataset_id: uuid.UUID) -> Dataset:
        dataset = self._datasets.get(project_id, dataset_id)
        if dataset is None:
            raise NotFoundError("dataset_not_found", "Dataset not found.")
        return dataset

    def _views(self, datasets: Sequence[Dataset]) -> Sequence[DatasetView]:
        files = self._files.with_latest_versions(d.file_id for d in datasets)
        return [DatasetView(d, *files[d.file_id]) for d in datasets]


def _displayable(value: Any) -> str | int | float | bool | None:
    if value is FORMULA_WITHOUT_RESULT:
        return None
    if isinstance(value, (dt.date, dt.time)):
        return value.isoformat()
    if value is None or isinstance(value, (str, int, float, bool)):
        return value
    return str(value)
