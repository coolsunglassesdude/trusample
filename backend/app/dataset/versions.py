"""Named datasets and their versions: uploading, reading and listing them.

Every upload is a new version of one dataset, stored at once and read by a background
job. The original is only ever read, and no version replaces another.
"""

import logging
import time
import uuid
from collections.abc import Iterable, Iterator, Sequence
from contextlib import AbstractContextManager, contextmanager
from dataclasses import dataclass
from datetime import datetime
from itertools import islice
from typing import BinaryIO

from sqlalchemy import func, select
from sqlalchemy.orm import Session, aliased

from app.activity.log import record_activity
from app.config import Settings
from app.database.dataset_repositories import NamedDatasetRepository
from app.database.models import (
    ActivityType,
    Dataset,
    DatasetStatus,
    DatasetVersion,
    Experiment,
    NamedDataset,
    PreparationEntry,
    ProcessingStatus,
    ProjectFile,
)
from app.database.repositories import FileRepository
from app.dataset.display import as_text
from app.dataset.profile import TableProfile, data_rows
from app.dataset.reading import DATASET_FILE_TYPES, NO_TABLE, Table
from app.dataset.service import DatasetService
from app.ingestion.incoming import IncomingFile
from app.ingestion.service import IngestionService
from app.ingestion.storage import OriginalStorage
from app.ingestion.validation import check_upload
from app.jobs.queue import JobFailure, JobKind, JobQueue
from app.project_brain.errors import (
    BrainError,
    ConflictError,
    InvalidError,
    NotFoundError,
)
from app.project_brain.transactions import transaction

# Log IDs only: names and values may be sensitive research information.
logger = logging.getLogger(__name__)

PROCESS_VERSION = "process_dataset_version"  # migration 0013 adds such jobs too

DataRow = list[str | None]


@dataclass(frozen=True)
class NewDataset:
    name: str
    experiment_id: uuid.UUID | None
    description: str


@dataclass(frozen=True)
class VersionView:
    version: DatasetVersion
    dataset: NamedDataset
    file: ProjectFile
    experiment_name: str
    latest_version: int

    @property
    def profile(self) -> TableProfile | None:
        """None while processing, or if the file could not be read."""
        if self.version.status is not DatasetStatus.PROCESSED:
            return None
        return TableProfile.model_validate(self.version.profile)


class DatasetVersionService:
    """Callers must already have checked access to the project."""

    def __init__(
        self,
        session: Session,
        storage: OriginalStorage,
        settings: Settings,
        jobs: JobQueue,
    ):
        self._session = session
        self._settings = settings
        self._jobs = jobs
        self._names = NamedDatasetRepository(session)
        self._ingestion = IngestionService(settings, storage, FileRepository(session))
        self._tables = DatasetService(session, storage, settings)

    # Reading

    def list(self, project_id: uuid.UUID) -> Sequence[VersionView]:
        """Every version of every dataset, the newest upload first."""
        rows = self._session.execute(
            _VIEW.where(NamedDataset.project_id == project_id).order_by(
                ProjectFile.uploaded_at.desc(),
                DatasetVersion.version.desc(),
                DatasetVersion.id,
            )
        )
        return [VersionView(*row) for row in rows]

    def get(
        self, project_id: uuid.UUID, dataset_id: uuid.UUID, version: int
    ) -> VersionView:
        row = self._session.execute(
            _VIEW.where(
                NamedDataset.id == dataset_id,
                NamedDataset.project_id == project_id,
                DatasetVersion.version == version,
            )
        ).one_or_none()
        if row is None:
            # Same answer for "missing" and "in another project".
            raise NotFoundError(
                "dataset_version_not_found", "This dataset version does not exist."
            )
        return VersionView(*row)

    def get_read(
        self, project_id: uuid.UUID, dataset_id: uuid.UUID, version: int
    ) -> VersionView:
        """Refuses versions without a profile, and says why there is none."""
        view = self.get(project_id, dataset_id, version)
        if view.version.status is DatasetStatus.PROCESSING:
            raise ConflictError(
                "dataset_processing", "This dataset is still being processed."
            )
        if view.profile is None:
            raise ConflictError("dataset_failed", view.version.failure_reason or "")
        return view

    def version_numbers(self, dataset_id: uuid.UUID) -> Sequence[int]:
        """The latest first."""
        return self._session.scalars(
            select(DatasetVersion.version)
            .where(DatasetVersion.dataset_id == dataset_id)
            .order_by(DatasetVersion.version.desc())
        ).all()

    def open_original(
        self, project_id: uuid.UUID, dataset_id: uuid.UUID, version: int
    ) -> tuple[ProjectFile, BinaryIO]:
        """The unchanged upload. The caller must close the stream."""
        file = self.get(project_id, dataset_id, version).file
        return file, self._ingestion.open_original(file)

    def rows(
        self,
        project_id: uuid.UUID,
        dataset_id: uuid.UUID,
        version: int,
        *,
        page: int,
        page_size: int,
    ) -> tuple[Sequence[DataRow], int]:
        """One page of the rows in file order, and the total number."""
        view = self.get_read(project_id, dataset_id, version)
        rows = self.read_rows(view, start=(page - 1) * page_size, count=page_size)
        return rows, view.profile.row_count

    def read_rows(
        self, view: VersionView, *, start: int, count: int
    ) -> Sequence[DataRow]:
        """Values as they are written. Only blank ones are None."""
        width = len(view.profile.columns)
        if start >= view.profile.row_count:
            return []
        with self.open_table(view) as table:
            found = []
            for row in islice(data_rows(table), start, start + count):
                values = [as_text(value) for value in row[:width]]
                found.append(values + [None] * (width - len(values)))
            return found

    def numbered_rows(
        self, view: VersionView, numbers: Iterable[int]
    ) -> Sequence[tuple[int, DataRow]]:
        """Rows by their number in the file, where the header is usually row 1."""
        wanted = set(numbers)
        width = len(view.profile.columns)
        found = []
        with self.open_table(view) as table:
            for number, row in table.rows:
                if len(found) == len(wanted):
                    break
                if number in wanted:
                    values = [as_text(value) for value in row[:width]]
                    found.append((number, values + [None] * (width - len(values))))
        return found

    def open_table(self, view: VersionView) -> AbstractContextManager[Table]:
        """The table of a version that was read, from the original file."""
        return self._tables.open(view.dataset.project_id, view.version.table_id)

    # Preparing

    @contextmanager
    def preparing(self, view: VersionView) -> Iterator[None]:
        """Save researchers' changes to a version one after another."""
        with self._saving():
            self._names.lock_version(view.version.id)
            # What was read before the lock may have changed since.
            self._session.expire_all()
            yield
        self._session.expire_all()

    def log(
        self, view: VersionView, descriptions: Iterable[str], *, user_id: str, at: datetime
    ) -> None:
        """Add to the Transformation Log. Only inside ``preparing``."""
        entries = self.log_entries(view.version.id)
        last = entries[-1].position if entries else 0
        for position, description in enumerate(descriptions, start=last + 1):
            self._session.add(
                PreparationEntry(
                    version_id=view.version.id,
                    position=position,
                    description=description,
                    user_id=user_id,
                    occurred_at=at,
                )
            )

    def log_entries(self, version_id: uuid.UUID) -> Sequence[PreparationEntry]:
        """What researchers did, in order."""
        return self._session.scalars(
            select(PreparationEntry)
            .where(PreparationEntry.version_id == version_id)
            .order_by(PreparationEntry.position)
        ).all()

    # Uploading

    def upload(
        self,
        project_id: uuid.UUID,
        incoming: IncomingFile,
        target: NewDataset | uuid.UUID,
        *,
        user_id: str,
    ) -> tuple[NamedDataset, int]:
        """Store a file as a new dataset, or as the next version of an existing one.

        Raises IngestionError if the file was not accepted (nothing is kept).
        """
        check_upload(incoming, DATASET_FILE_TYPES, self._settings.max_file_size_bytes)
        self._check_target(project_id, target)  # before storing anything
        added: list[tuple[NamedDataset, int]] = []

        def add_version(file: ProjectFile) -> None:
            # Checked again, because another upload may have come first.
            dataset = self._find_or_create(project_id, target, user_id)
            version = DatasetVersion(
                id=uuid.uuid4(),
                dataset_id=dataset.id,
                version=self._names.latest_version(dataset.id) + 1,
                file_id=file.id,
                status=DatasetStatus.PROCESSING,
            )
            self._session.add(version)
            self._jobs.add(
                self._session,
                PROCESS_VERSION,
                {"version_id": str(version.id)},
                user_id=user_id,
            )
            record_activity(
                self._session,
                project_id,
                ActivityType.DATASET_REGISTERED,
                subject=f"{dataset.name} v{version.version}",
                user_id=user_id,
            )
            added.append((dataset, version.version))

        file = self._ingestion.store(
            incoming,
            project_id=project_id,
            uploaded_by=user_id,
            lineage_key=f"dataset:{_lineage(target)}",
            also=add_version,
        )
        dataset, number = added[-1]  # there is one for each attempt to number it
        logger.info(
            "Dataset uploaded project=%s id=%s version=%d file=%s",
            project_id, dataset.id, number, file.id,
        )
        return dataset, number

    def _find_or_create(
        self, project_id: uuid.UUID, target: NewDataset | uuid.UUID, user_id: str
    ) -> NamedDataset:
        self._check_target(project_id, target)
        if isinstance(target, uuid.UUID):
            return self._session.get_one(NamedDataset, target)
        return self._names.add(
            project_id=project_id,
            experiment_id=target.experiment_id,
            name=target.name,
            description=target.description,
            created_by=user_id,
        )

    def _check_target(
        self, project_id: uuid.UUID, target: NewDataset | uuid.UUID
    ) -> None:
        if isinstance(target, uuid.UUID):
            dataset = self._session.get(NamedDataset, target)
            if dataset is None or dataset.project_id != project_id:
                raise NotFoundError("dataset_not_found", "This dataset does not exist.")
            return
        if not target.name:
            raise InvalidError("name_required", "Enter a name.")
        if self._names.is_taken(project_id, target.name):
            raise InvalidError(
                "name_taken", f'A dataset named "{target.name}" already exists.'
            )
        experiment = target.experiment_id and self._session.get(
            Experiment, target.experiment_id
        )
        if not experiment or experiment.project_id != project_id:
            raise InvalidError("experiment_required", "Choose an experiment.")

    # Processing, in a background job

    def process(self, version_id: uuid.UUID) -> None:
        version = self._session.get(DatasetVersion, version_id)
        if version is None or version.status is not DatasetStatus.PROCESSING:
            return
        file = self._session.get_one(ProjectFile, version.file_id)
        # It is read twice, but the time limit is for both together.
        end = time.monotonic() + self._settings.max_file_processing_seconds
        if file.processing_status is not ProcessingStatus.COMPLETED:
            self._ingestion.process(file)
        try:
            if file.processing_status is not ProcessingStatus.COMPLETED:
                raise InvalidError("file_unreadable", file.processing_error or "")
            self._read(version, file, seconds=end - time.monotonic())
        except BrainError as error:
            self._session.rollback()
            with self._saving():
                self.mark_failed(version_id, error.message)

    def _read(
        self, version: DatasetVersion, file: ProjectFile, *, seconds: float
    ) -> None:
        """Find and describe the table, and save both or neither."""
        # Datasets from before versions existed already have a table.
        table = version.table_id and self._session.get_one(Dataset, version.table_id)
        described = self._tables.describe(
            file,
            table.sheet_name if table else None,
            table.header_row if table else None,
            seconds=seconds,
        )
        profile = described.profile
        with self._saving():
            if not table:
                if not profile.row_count:
                    raise InvalidError("no_table", NO_TABLE)
                dataset = self._session.get_one(NamedDataset, version.dataset_id)
                table = Dataset(
                    id=uuid.uuid4(),
                    project_id=dataset.project_id,
                    experiment_id=dataset.experiment_id,
                    file_id=file.id,
                    file_version=file.version,
                    sheet_name=described.sheet_name,
                    header_row=described.header_row,
                    replaces_dataset_id=self._names.previous_table(version),
                    inspection=described.inspection.model_dump(mode="json"),
                    created_by=file.uploaded_by,
                )
                self._session.add(table)
                self._session.flush()  # the version refers to it
                version.table_id = table.id
            version.profile = profile.model_dump(mode="json")
            version.status = DatasetStatus.PROCESSED
        logger.info("Dataset version read id=%s rows=%d", version.id, profile.row_count)

    def mark_failed(self, version_id: uuid.UUID, reason: str) -> None:
        """Without committing."""
        version = self._session.get(DatasetVersion, version_id)
        if version and version.status is DatasetStatus.PROCESSING:
            version.status = DatasetStatus.FAILED
            version.failure_reason = reason or "The file could not be read."

    def _saving(self):
        return transaction(
            self._session, "edit_conflict", "Something changed meanwhile. Try again."
        )


def _lineage(target: NewDataset | uuid.UUID) -> str:
    """Files are numbered by it. Researchers only see the number of the version."""
    return str(target) if isinstance(target, uuid.UUID) else f"new:{target.name.lower()}"


_OTHER = aliased(DatasetVersion)
_VIEW = (
    select(
        DatasetVersion,
        NamedDataset,
        ProjectFile,
        Experiment.name,
        select(func.max(_OTHER.version))
        .where(_OTHER.dataset_id == DatasetVersion.dataset_id)
        .correlate(DatasetVersion)
        .scalar_subquery(),
    )
    .join(NamedDataset, NamedDataset.id == DatasetVersion.dataset_id)
    .join(ProjectFile, ProjectFile.id == DatasetVersion.file_id)
    .join(Experiment, Experiment.id == NamedDataset.experiment_id)
)


def register_dataset_jobs(
    jobs: JobQueue, storage: OriginalStorage, settings: Settings
) -> None:
    def service(session: Session) -> DatasetVersionService:
        return DatasetVersionService(session, storage, settings, jobs)

    def run(session: Session, payload: dict) -> None:
        service(session).process(uuid.UUID(payload["version_id"]))

    def on_failure(session: Session, payload: dict, failure: JobFailure) -> None:
        version_id = uuid.UUID(payload["version_id"])
        service(session).mark_failed(version_id, failure.message)

    jobs.register(PROCESS_VERSION, JobKind(run, on_failure, lane="files"))
