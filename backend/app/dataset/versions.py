"""Named datasets and their versions: uploading, reading and listing them.

Every upload is a new version of one dataset, stored at once and read by a background
job. The original is only ever read, and no version replaces another. Rows are shown and
checked from a copy that the job prepares, see ``rows.py``.
"""

import logging
import time
import uuid
from collections.abc import Iterable, Iterator, Sequence
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime
from typing import BinaryIO

from sqlalchemy import func, select, update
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
    Project,
    ProjectFile,
)
from app.database.repositories import FileRepository
from app.dataset.profile import TableProfile
from app.dataset.reading import DATASET_FILE_TYPES, NO_TABLE
from app.dataset.rows import DamagedRowsError, PreparedRows
from app.dataset.service import DatasetService, PreparedTable, rows_folder
from app.ingestion.incoming import IncomingFile
from app.ingestion.service import IngestionService
from app.ingestion.storage import OriginalStorage
from app.ingestion.validation import check_upload
from app.jobs.queue import JobFailure, JobKind, JobQueue
from app.project_brain.deletion import discard_patiently
from app.project_brain.errors import (
    BrainError,
    ConflictError,
    InvalidError,
    NotFoundError,
)
from app.project_brain.transactions import transaction
from app.usage import UsageLimits

# Log IDs only: names and values may be sensitive research information.
logger = logging.getLogger(__name__)

PROCESS_VERSION = "process_dataset_version"  # 0013 and 0025 add such jobs too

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
        self._storage = storage
        self._settings = settings
        self._jobs = jobs
        self._usage = UsageLimits(session, settings)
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
        """Values as they are written, but long texts are cut. Only blank ones are None."""
        with self.prepared_rows(view) as rows:
            return [row for _, row in rows.shown(start, count, len(view.profile.columns))]

    def numbered_rows(
        self, view: VersionView, numbers: Iterable[int]
    ) -> Sequence[tuple[int, DataRow]]:
        """Rows by their number in the file, where the header is usually row 1."""
        with self.prepared_rows(view) as rows:
            return rows.shown_numbers(set(numbers), len(view.profile.columns))

    @contextmanager
    def prepared_rows(self, view: VersionView) -> Iterator[PreparedRows]:
        """The rows of a version that was read, from their prepared copy.

        If it is missing or damaged, a job makes a new one from the original.
        """
        table = self._session.get_one(Dataset, view.version.table_id)
        if table.rows_key is None and view.version.failure_reason:
            raise ConflictError("dataset_failed", view.version.failure_reason)
        try:
            if table.rows_key:
                with self._storage.open(table.rows_key) as stream:
                    yield PreparedRows(stream)
                return
        except (FileNotFoundError, DamagedRowsError) as error:
            logger.error(
                "Prepared rows lost id=%s error=%s", view.version.id, type(error).__name__
            )
            self._prepare_again(view, table)
        raise ConflictError(
            "dataset_preparing",
            "This dataset is being prepared for viewing. Try again in a moment.",
        )

    def _prepare_again(self, view: VersionView, table: Dataset) -> None:
        with self._saving():
            # Of simultaneous requests, only one adds a job.
            forgotten = self._session.execute(
                update(Dataset)
                .where(Dataset.id == table.id, Dataset.rows_key == table.rows_key)
                .values(rows_key=None, rows_bytes=None)
                .execution_options(synchronize_session=False)
            )
            if forgotten.rowcount:
                self._add_job(
                    view.dataset.project_id, view.version.id, table.created_by
                )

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
            self._add_job(project_id, version.id, user_id)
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

    def _add_job(
        self, project_id: uuid.UUID, version_id: uuid.UUID, user_id: str
    ) -> None:
        # The project too, to find the files if it is deleted meanwhile.
        payload = {"version_id": str(version_id), "project_id": str(project_id)}
        self._jobs.add(self._session, PROCESS_VERSION, payload, user_id=user_id)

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

    def process(self, version_id: uuid.UUID, project_id: uuid.UUID | None) -> None:
        """Read a new version, or only prepare its rows if it was read before.

        It can be repeated: what is done already is not done again, and files that an
        interrupted attempt left behind are deleted.
        """
        version = self._session.get(DatasetVersion, version_id)
        if version and self._is_waiting(version):
            self._process(version)
        self._session.rollback()  # no transaction is open during the work
        if project_id:  # not in jobs from before there were such files
            discard_patiently(lambda: self._discard_leftovers(project_id, version_id))
            self._session.rollback()

    def _is_waiting(self, version: DatasetVersion) -> bool:
        if version.status is DatasetStatus.PROCESSED:
            return self._session.get_one(Dataset, version.table_id).rows_key is None
        return version.status is DatasetStatus.PROCESSING

    def _discard_leftovers(self, project_id: uuid.UUID, version_id: uuid.UUID) -> None:
        """Files of this version that no record refers to. Raises OSError if in use."""
        key = self._session.scalar(
            select(Dataset.rows_key)
            .join(DatasetVersion, DatasetVersion.table_id == Dataset.id)
            .where(DatasetVersion.id == version_id)
        )
        if key:
            self._storage.discard_others(key)
        elif self._session.get(Project, project_id):
            self._storage.discard_folder(rows_folder(project_id, version_id))
        else:  # its folder may have been made again after it was deleted
            self._storage.discard_folder(str(project_id))

    def _process(self, version: DatasetVersion) -> None:
        version_id = version.id
        is_new = version.status is DatasetStatus.PROCESSING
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
            if not is_new:
                # It could be read before, so perhaps the storage is only unavailable. The
                # job fails, and the daily cleanup tries again.
                raise
            with self._saving():
                self.mark_failed(version_id, error.message)

    def _read(
        self, version: DatasetVersion, file: ProjectFile, *, seconds: float
    ) -> None:
        """Find and describe the table, prepare its rows, and save all or nothing."""
        # Datasets that were read before have one, and may only lack the rows.
        table = version.table_id and self._session.get_one(Dataset, version.table_id)
        sheet_name, header_row = (
            (table.sheet_name, table.header_row) if table else (None, None)
        )
        version_id = version.id
        self._session.commit()  # no transaction is open during the work
        with self._tables.prepare(
            file, sheet_name, header_row, version_id, seconds=seconds
        ) as prepared:
            prepared.is_saved = self._save(version_id, file, prepared)
        if prepared.is_saved:
            logger.info(
                "Dataset version read id=%s rows=%d bytes=%d",
                version_id,
                prepared.described.profile.row_count,
                prepared.rows_bytes,
            )

    def _save(
        self, version_id: uuid.UUID, file: ProjectFile, prepared: PreparedTable
    ) -> bool:
        """Return False if it is not needed any more."""
        described, profile = prepared.described, prepared.described.profile
        with self._saving():
            self._names.lock_version(version_id)
            # Meanwhile another server may have done it, or the project was deleted.
            self._session.expire_all()
            version = self._session.get(DatasetVersion, version_id)
            if version is None or not self._is_waiting(version):
                return False
            is_new = version.status is DatasetStatus.PROCESSING
            table = version.table_id and self._session.get_one(Dataset, version.table_id)
            if not is_new and not _is_same_table(version.profile, profile):
                logger.error("Original altered file=%s", version.file_id)
                raise InvalidError("file_unreadable", "The original file has changed.")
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
            if is_new:
                version.profile = profile.model_dump(mode="json")
                version.status = DatasetStatus.PROCESSED
            version.failure_reason = None
            table.rows_key = prepared.rows_key
            table.rows_bytes = prepared.rows_bytes
            # Datasets that could be used before must not stop working because of a limit.
            self._usage.add_rows(
                table.created_by, prepared.rows_bytes, may_refuse=is_new
            )
        return True

    def mark_failed(self, version_id: uuid.UUID, reason: str) -> None:
        """Without committing. A version that was read before stays so."""
        version = self._session.get(DatasetVersion, version_id)
        if version and self._is_waiting(version):
            if version.status is DatasetStatus.PROCESSING:
                version.status = DatasetStatus.FAILED
            version.failure_reason = reason or "The file could not be read."

    def _saving(self):
        return transaction(
            self._session, "edit_conflict", "Something changed meanwhile. Try again."
        )


def _is_same_table(old: dict, new: TableProfile) -> bool:
    known = TableProfile.model_validate(old)
    return known.row_count == new.row_count and (
        [column.name for column in known.columns] == [c.name for c in new.columns]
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
        project_id = payload.get("project_id")
        service(session).process(
            uuid.UUID(payload["version_id"]), project_id and uuid.UUID(project_id)
        )

    def on_failure(session: Session, payload: dict, failure: JobFailure) -> None:
        version_id = uuid.UUID(payload["version_id"])
        service(session).mark_failed(version_id, failure.message)

    jobs.register(PROCESS_VERSION, JobKind(run, on_failure, lane="files"))
