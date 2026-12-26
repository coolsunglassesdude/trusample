"""The common ingestion pipeline used by every file source."""

import logging
import uuid
from collections.abc import Sequence

from sqlalchemy.exc import SQLAlchemyError

from app.config import Settings
from app.database.models import ProcessingStatus, ProjectFile
from app.database.repositories import FileRepository
from app.ingestion.errors import IngestionError, ParseError
from app.ingestion.incoming import IncomingFile
from app.ingestion.parsers import PARSERS
from app.ingestion.storage import OriginalStorage
from app.ingestion.validation import validate

# Log IDs, codes and exception types only: filenames, exception messages and
# file content may all reveal sensitive research information.
logger = logging.getLogger(__name__)


class IngestionService:
    def __init__(
        self, settings: Settings, storage: OriginalStorage, files: FileRepository
    ):
        self._settings = settings
        self._storage = storage
        self._files = files

    def ingest(
        self, incoming: IncomingFile, *, project_id: uuid.UUID, uploaded_by: str
    ) -> ProjectFile:
        """Validate, store, record and parse one file.

        The caller must already have checked that the user may access the project.
        Raises IngestionError if the file was not accepted (nothing is kept).
        A file that is accepted but cannot be parsed is returned as ``failed``.
        """
        file_type = validate(incoming, self._settings)

        file_id = uuid.uuid4()
        storage_key = f"{project_id}/{file_id}{file_type.extension}"
        try:
            stored = self._storage.save(storage_key, incoming.stream)
        except Exception as error:
            logger.error(
                "Storage failed project=%s file=%s error=%s",
                project_id, file_id, type(error).__name__,
            )
            raise IngestionError(
                "storage_error", "The file could not be stored.", server_fault=True
            ) from error

        try:
            record = self._files.add_as_next_version(
                id=file_id,
                project_id=project_id,
                original_filename=incoming.filename,
                source_type=incoming.source_type,
                source_path=incoming.source_path,
                source_file_id=incoming.source_file_id,
                lineage_key=incoming.lineage_key,
                file_type=file_type.name,
                size_bytes=stored.size_bytes,
                sha256=stored.sha256,
                storage_key=storage_key,
                processing_status=ProcessingStatus.UPLOADED,
                uploaded_by=uploaded_by,
            )
        except SQLAlchemyError as error:
            logger.error(
                "Record failed project=%s file=%s error=%s",
                project_id, file_id, type(error).__name__,
            )
            self._discard(storage_key, file_id)
            raise IngestionError(
                "record_error", "The file could not be recorded.", server_fault=True
            ) from error

        self._parse(record)
        logger.info(
            "Ingested project=%s file=%s type=%s size=%d status=%s",
            project_id, file_id, record.file_type, record.size_bytes,
            record.processing_status.value,
        )
        return record

    def list_files(
        self, project_id: uuid.UUID, *, limit: int, offset: int
    ) -> tuple[Sequence[ProjectFile], int]:
        return self._files.list(project_id, limit=limit, offset=offset)

    def _parse(self, record: ProjectFile) -> None:
        # Synchronous for V1. To use a job queue later, enqueue the file ID here
        # and leave the record as "pending".
        parser = PARSERS.get(record.file_type)
        if parser is None:
            record.processing_status = ProcessingStatus.PENDING
            self._files.save(record)
            return

        record.processing_status = ProcessingStatus.PROCESSING
        self._files.save(record)
        try:
            with self._storage.open(record.storage_key) as original:
                record.parse_summary = parser(original)
            record.processing_status = ProcessingStatus.COMPLETED
        except Exception as error:  # malformed input can raise almost anything
            logger.warning(
                "Parsing failed file=%s error=%s", record.id, type(error).__name__
            )
            record.processing_status = ProcessingStatus.FAILED
            record.processing_error = (
                str(error)
                if isinstance(error, ParseError)
                else "The file could not be read. It may be damaged."
            )
        self._files.save(record)

    def _discard(self, storage_key: str, file_id: uuid.UUID) -> None:
        try:
            self._storage.discard(storage_key)
        except OSError as error:
            logger.error(
                "Orphaned original file=%s error=%s", file_id, type(error).__name__
            )
