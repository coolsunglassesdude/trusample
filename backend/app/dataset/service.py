"""Registers uploaded files as research datasets and inspects them."""

import logging
import uuid
from collections.abc import Iterator, Sequence
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import PurePath
from typing import BinaryIO

from sqlalchemy.orm import Session

from app.config import Settings
from app.database.brain_repositories import ExperimentRepository
from app.database.dataset_repositories import (
    DatasetRepository,
    NamedDatasetRepository,
)
from app.database.models import Dataset, DatasetStatus, DatasetVersion, ProjectFile
from app.database.repositories import FileRepository
from app.dataset.display import Displayed, displayable, is_shortened
from app.dataset.inspection import Inspection
from app.dataset.profile import TableProfile
from app.dataset.reading import (
    DATASET_FILE_TYPES,
    Table,
    is_blank,
    open_table,
)
from app.dataset.rows import DamagedRowsError, PreparedRows
from app.ingestion.errors import ParseError
from app.ingestion.isolation import read_apart
from app.ingestion.storage import OriginalStorage
from app.project_brain.errors import BrainError, InvalidError, NotFoundError
from app.project_brain.transactions import transaction

# Log IDs and exception types only: names and values may be sensitive.
logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class DatasetView:
    dataset: Dataset
    file: ProjectFile
    latest_file_version: int


@dataclass(frozen=True)
class DescribedTable:
    sheet_name: str | None
    header_row: int
    inspection: Inspection
    profile: TableProfile


@dataclass
class PreparedTable:
    described: DescribedTable
    rows_key: str
    rows_bytes: int
    is_saved: bool = False  # set it once the record with the key was committed


@dataclass(frozen=True)
class Preview:
    columns: list[str | None]
    rows: list[tuple[int, list[Displayed]]]
    has_shortened_text: bool


def rows_folder(project_id: uuid.UUID, version_id: uuid.UUID) -> str:
    """Where the prepared copy of a version is, and what is left of failed attempts."""
    # Short, because Windows refuses paths of more than 260 characters.
    return f"{project_id}/rows/{version_id.hex}"


class DatasetService:
    """Callers must already have checked access to the project."""

    def __init__(self, session: Session, storage: OriginalStorage, settings: Settings):
        self._session = session
        self._storage = storage
        self._settings = settings
        self._datasets = DatasetRepository(session)
        self._names = NamedDatasetRepository(session)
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

        version_id = uuid.uuid4()
        with self.prepare(file, sheet_name, header_row, version_id) as prepared:
            described = prepared.described
            dataset = Dataset(
                id=uuid.uuid4(),
                project_id=project_id,
                experiment_id=experiment_id,
                file_id=file.id,
                file_version=file.version,
                sheet_name=described.sheet_name,
                header_row=header_row,
                replaces_dataset_id=replaces_dataset_id,
                inspection=described.inspection.model_dump(mode="json"),
                rows_key=prepared.rows_key,
                rows_bytes=prepared.rows_bytes,
                created_by=user_id,
            )
            with transaction(
                self._session, "edit_conflict", "Something changed meanwhile. Try again."
            ):
                self._datasets.add(dataset)
                self._session.flush()  # its version refers to it
                self._add_version(version_id, dataset, file, described.profile)
            prepared.is_saved = True
        logger.info("Dataset registered project=%s id=%s", project_id, dataset.id)
        return self._views([dataset])[0]

    def _add_version(
        self,
        version_id: uuid.UUID,
        table: Dataset,
        file: ProjectFile,
        profile: TableProfile,
    ) -> None:
        """Make it the next version of what it replaces, or a new named dataset."""
        dataset_id = self._names.dataset_of(table.replaces_dataset_id)
        if dataset_id is None:
            name = self._names.free_name(
                table.project_id, PurePath(file.original_filename).stem
            )
            dataset_id = self._names.add(
                project_id=table.project_id,
                experiment_id=table.experiment_id,
                name=name,
                description="",
                created_by=table.created_by,
                id=table.id,
            ).id
        self._session.add(
            DatasetVersion(
                id=version_id,
                dataset_id=dataset_id,
                version=self._names.latest_version(dataset_id) + 1,
                file_id=file.id,
                status=DatasetStatus.PROCESSED,
                table_id=table.id,
                profile=profile.model_dump(mode="json"),
            )
        )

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
        rows = []
        shortened = False
        with self.open(project_id, dataset_id) as table:
            for number, row in table.rows:
                if all(is_blank(value) for value in row):
                    continue
                values = list(row[: len(columns)])
                values += [None] * (len(columns) - len(values))
                shortened = shortened or any(is_shortened(value) for value in values)
                values = [displayable(value) for value in values]
                rows.append((number, values))
                if len(rows) == limit:
                    break
        return Preview([column.name for column in columns], rows, shortened)

    @contextmanager
    def open(self, project_id: uuid.UUID, dataset_id: uuid.UUID) -> Iterator[Table]:
        """Read a dataset's table from its original file.

        Only the first endpoints do this, in the server itself. See ``prepare``.
        """
        dataset = self._require(project_id, dataset_id)
        file = self._files.get(project_id, dataset.file_id)
        with self._open(file, dataset.sheet_name, dataset.header_row) as table:
            yield table

    @contextmanager
    def prepare(
        self,
        file: ProjectFile,
        sheet_name: str | None,
        header_row: int | None,
        version_id: uuid.UUID,
        *,
        seconds: float | None = None,
    ) -> Iterator[PreparedTable]:
        """Describe a table, and copy its rows to a file that can be read page by page.

        Without a header row, it is the file's only table. See ``read_apart`` for
        ``seconds``. The copy only exists under its key if it is complete, and is deleted
        at the end unless ``is_saved``.
        """
        # Another name each time: an interrupted attempt may have left a file.
        key = f"{rows_folder(file.project_id, version_id)}/{uuid.uuid4().hex[:12]}.rows"
        with self._storage.draft(key) as draft:
            with self._reading(file) as original:
                found = read_apart(
                    "table",
                    original,
                    self._settings,
                    seconds=seconds,
                    rows=draft.stream,
                    file_type=file.file_type,
                    sheet_name=sheet_name,
                    header_row=header_row,
                )
                described = DescribedTable(
                    found["sheet_name"],
                    found["header_row"],
                    Inspection.model_validate(found["inspection"]),
                    TableProfile.model_validate(found["profile"]),
                )
                rows = PreparedRows(draft.stream)
                if (
                    rows.row_count != described.profile.row_count
                    or rows.size_in_memory > self._settings.max_prepared_dataset_bytes
                ):
                    raise DamagedRowsError
            prepared = PreparedTable(described, key, draft.publish())
        try:
            yield prepared
        finally:
            if not prepared.is_saved:
                self._discard(key)

    def _discard(self, key: str) -> None:
        try:
            self._storage.discard(key)
        except FileNotFoundError:
            pass  # it was deleted together with the project
        except OSError as error:  # a job tries again, see ``versions.py``
            logger.warning("Prepared rows kept error=%s", type(error).__name__)

    @contextmanager
    def _open(
        self, file: ProjectFile, sheet_name: str | None, header_row: int
    ) -> Iterator[Table]:
        with (
            self._reading(file) as original,
            open_table(
                original, file.file_type, sheet_name=sheet_name, header_row=header_row
            ) as table,
        ):
            yield table

    @contextmanager
    def _reading(self, file: ProjectFile) -> Iterator[BinaryIO]:
        """The original, with every problem turned into one for the researcher."""
        try:
            with self._storage.open(file.storage_key) as original:
                yield original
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
