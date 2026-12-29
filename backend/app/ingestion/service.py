"""The common ingestion pipeline used by every file source."""

import hashlib
import io
import logging
import uuid
from collections.abc import Callable, Sequence
from typing import BinaryIO

from app.config import Settings
from app.database.models import DocumentPassage, ProcessingStatus, ProjectFile
from app.database.repositories import FileRepository
from app.ingestion.errors import IngestionError, ParseError
from app.ingestion.incoming import IncomingFile
from app.ingestion.isolation import read_apart
from app.ingestion.parsers import EXTRACTORS, PARSERS
from app.ingestion.storage import OriginalStorage
from app.ingestion.validation import validate
from app.project_brain.errors import BrainError, InvalidError, NotFoundError
from app.usage import UsageLimits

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
        self._usage = UsageLimits(files.session, settings)

    def ingest(
        self, incoming: IncomingFile, *, project_id: uuid.UUID, uploaded_by: str
    ) -> ProjectFile:
        """Validate, store, record and parse one file.

        The caller must already have checked that the user may access the project.
        Raises IngestionError if the file was not accepted (nothing is kept).
        A file that is accepted but cannot be parsed is returned as ``failed``.
        """
        record = self.store(incoming, project_id=project_id, uploaded_by=uploaded_by)
        self.process(record)
        logger.info(
            "Ingested project=%s file=%s type=%s size=%d status=%s",
            project_id, record.id, record.file_type, record.size_bytes,
            record.processing_status.value,
        )
        return record

    def store(
        self,
        incoming: IncomingFile,
        *,
        project_id: uuid.UUID,
        uploaded_by: str,
        lineage_key: str | None = None,
        also: Callable[[ProjectFile], None] | None = None,
    ) -> ProjectFile:
        """Validate, store and record one file, to be processed later.

        Files with the same ``lineage_key`` are versions of one another. ``also`` adds
        records that must be saved together with this one. Raises LimitError if this person
        may not upload it now.
        """
        size = incoming.stream.seek(0, io.SEEK_END)
        self._usage.check_upload(uploaded_by, size)  # before writing it to the disk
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

        def add_together(record: ProjectFile) -> None:
            if also:
                also(record)
            self._usage.add_upload(uploaded_by, stored.size_bytes)

        try:
            return self._files.add_as_next_version(
                also=add_together,
                id=file_id,
                project_id=project_id,
                original_filename=incoming.filename,
                source_type=incoming.source_type,
                source_path=incoming.source_path,
                source_file_id=incoming.source_file_id,
                lineage_key=lineage_key or incoming.lineage_key,
                file_type=file_type.name,
                size_bytes=stored.size_bytes,
                sha256=stored.sha256,
                storage_key=storage_key,
                processing_status=ProcessingStatus.UPLOADED,
                uploaded_by=uploaded_by,
            )
        except BrainError:  # refused by ``add_together``
            self._discard(storage_key, file_id)
            raise
        except Exception as error:
            logger.error(
                "Record failed project=%s file=%s error=%s",
                project_id, file_id, type(error).__name__,
            )
            self._discard(storage_key, file_id)
            raise IngestionError(
                "record_error", "The file could not be recorded.", server_fault=True
            ) from error

    def open_original(self, record: ProjectFile) -> BinaryIO:
        """The unchanged upload. The caller must close the stream."""
        try:
            return self._storage.open(record.storage_key)
        except FileNotFoundError:
            logger.error("Original missing file=%s", record.id)
            raise NotFoundError(
                "original_missing", "The original file could not be found."
            ) from None

    def list_files(
        self, project_id: uuid.UUID, *, limit: int, offset: int
    ) -> tuple[Sequence[ProjectFile], int]:
        return self._files.list(project_id, limit=limit, offset=offset)

    def passages(
        self, project_id: uuid.UUID, file_id: uuid.UUID, *, limit: int, offset: int
    ) -> tuple[ProjectFile, Sequence[DocumentPassage], int]:
        """Return a document's record, some of its passages and their total number."""
        record = self._files.get(project_id, file_id)
        if record is None:
            # Same answer for "missing" and "in another project".
            raise NotFoundError("file_not_found", "The file is not in this project.")
        if record.file_type not in EXTRACTORS:
            raise InvalidError(
                "not_a_document", "Only PDF, Word and text files have passages."
            )
        return record, *self._files.passages(file_id, limit=limit, offset=offset)

    def rebuild_passages(self, record: ProjectFile) -> bool:
        """Extract a document again from its unchanged original.

        Returns False, and keeps any passages it already had, if that fails.
        """
        try:
            with self._storage.open(record.storage_key) as original:
                digest = hashlib.file_digest(original, "sha256").hexdigest()
        except OSError:
            digest = None
        if digest != record.sha256:
            logger.error("Original missing or altered file=%s", record.id)
            return False
        _, existing = self._files.passages(record.id, limit=1, offset=0)
        return self._process(record, keep_on_failure=existing > 0)

    def process(self, record: ProjectFile) -> None:
        """Read a stored file. The outcome is saved in its ``processing_status``."""
        if record.file_type not in PARSERS and record.file_type not in EXTRACTORS:
            record.processing_status = ProcessingStatus.PENDING
            self._files.save(record)
            return

        record.processing_status = ProcessingStatus.PROCESSING
        self._files.save(record)
        self._process(record)

    def _process(self, record: ProjectFile, *, keep_on_failure: bool = False) -> bool:
        """Read the original and save the result. Returns whether that worked."""
        try:
            with self._storage.open(record.storage_key) as original:
                content = read_apart(
                    "content", original, self._settings, file_type=record.file_type
                )
            record.parse_summary = content["summary"]
            record.processing_status = ProcessingStatus.COMPLETED
            record.processing_error = record.processing_error_code = None
            self._files.save_with_passages(record, content["passages"])
            return True
        except Exception as error:
            logger.warning(
                "Parsing failed file=%s error=%s", record.id, type(error).__name__
            )
            if keep_on_failure:
                return False
            if not isinstance(error, ParseError):
                error = ParseError("The file could not be read. It may be damaged.")
            record.parse_summary = None
            record.processing_status = ProcessingStatus.FAILED
            record.processing_error = str(error)
            record.processing_error_code = error.code
            self._files.save(record)
            return False

    def _discard(self, storage_key: str, file_id: uuid.UUID) -> None:
        try:
            self._storage.discard(storage_key)
        except OSError as error:
            logger.error(
                "Orphaned original file=%s error=%s", file_id, type(error).__name__
            )
