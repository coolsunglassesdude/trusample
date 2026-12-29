"""Project Brain documents: uploading, reading and reviewing them.

An upload is stored at once, and read by a background job. The researcher then decides
which requirements of a methodology document may drive validation, and verifies it.
"""

import logging
import uuid
from collections.abc import Iterator, Sequence
from contextlib import contextmanager, suppress
from dataclasses import dataclass
from typing import BinaryIO

from sqlalchemy import delete, func, select, update
from sqlalchemy.orm import Session

from app.activity.log import record_activity
from app.config import Settings
from app.database.models import (
    ActivityType,
    DatasetMapping,
    DatasetRun,
    Document,
    DocumentCategory,
    DocumentPassage,
    DocumentRequirement,
    DocumentStatus,
    Experiment,
    ProcessingStatus,
    ProjectFile,
    RequirementDecision,
    RequirementType,
    ResearchPassage,
    utc_now,
)
from app.database.repositories import FileRepository
from app.documents.statements import interpret
from app.documents.suggestions import suggest_requirements
from app.ingestion.incoming import IncomingFile
from app.ingestion.service import IngestionService
from app.ingestion.storage import OriginalStorage
from app.ingestion.validation import check_upload
from app.jobs.queue import JobFailure, JobKind, JobQueue
from app.project_brain.deletion import discard_patiently
from app.project_brain.errors import ConflictError, NotFoundError
from app.project_brain.transactions import transaction
from app.usage import UsageLimits

# Log IDs only: names and content may be sensitive research information.
logger = logging.getLogger(__name__)

PROCESS_DOCUMENT = "process_document"
DELETE_DOCUMENT_FILE = "delete_document_file"
# As in the frontend. Explanations and mappings load all of them.
MAX_CONFIRMED_REQUIREMENTS = 200
# As in the frontend. Research context may also be data.
FORMATS = {
    DocumentCategory.METHODOLOGY: ("pdf", "docx", "txt"),
    DocumentCategory.RESEARCH_CONTEXT: ("pdf", "docx", "txt", "csv", "xlsx"),
}
_LIMIT = (
    f"A document can have up to {MAX_CONFIRMED_REQUIREMENTS} confirmed requirements."
)


@dataclass(frozen=True)
class DocumentView:
    document: Document
    file: ProjectFile
    experiment_name: str | None
    run_count: int = 0  # validation runs that were made with it


@dataclass(frozen=True)
class DocumentDetailsView(DocumentView):
    requirements: Sequence[DocumentRequirement] = ()


class DocumentService:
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
        self._files = FileRepository(session)
        self._usage = UsageLimits(session, settings)
        self._ingestion = IngestionService(settings, storage, self._files)

    # Reading

    def list(self, project_id: uuid.UUID) -> Sequence[DocumentView]:
        """Every version of every document, the newest upload first."""
        rows = self._session.execute(
            _WITH_FILE.where(Document.project_id == project_id).order_by(
                ProjectFile.uploaded_at.desc(), Document.id
            )
        )
        return [DocumentView(*row) for row in rows]

    def get(self, project_id: uuid.UUID, document_id: uuid.UUID) -> DocumentDetailsView:
        row = self._session.execute(
            _WITH_FILE.where(
                Document.id == document_id, Document.project_id == project_id
            )
        ).one_or_none()
        if row is None:
            # Same answer for "missing" and "in another project".
            raise NotFoundError("document_not_found", "This document does not exist.")
        return DocumentDetailsView(*row, requirements=self._requirements(document_id))

    def open_original(
        self, project_id: uuid.UUID, document_id: uuid.UUID
    ) -> tuple[ProjectFile, BinaryIO]:
        """The unchanged upload. The caller must close the stream."""
        file = self.get(project_id, document_id).file
        return file, self._ingestion.open_original(file)

    # Uploading and removing

    def upload(
        self,
        project_id: uuid.UUID,
        incoming: IncomingFile,
        *,
        category: DocumentCategory,
        experiment_id: uuid.UUID | None,
        user_id: str,
    ) -> DocumentView:
        """Store a file and queue its processing.

        A file with the same name, category and experiment becomes a new version.
        Raises IngestionError if the file was not accepted (nothing is kept).
        """
        experiment = None
        if experiment_id:
            experiment = self._session.get(Experiment, experiment_id)
            if experiment is None or experiment.project_id != project_id:
                raise NotFoundError(
                    "experiment_not_found", "This experiment does not exist."
                )
        check_upload(incoming, FORMATS[category], self._settings.max_file_size_bytes)
        documents: list[Document] = []

        def add_document(file: ProjectFile) -> None:
            document = Document(
                id=uuid.uuid4(),
                project_id=project_id,
                experiment_id=experiment_id,
                file_id=file.id,
                category=category,
                status=DocumentStatus.PROCESSING,
            )
            self._session.add(document)
            self._queue_processing(document.id, user_id)
            self._record(
                ActivityType.DOCUMENT_UPLOADED, project_id, incoming.filename, user_id
            )
            documents.append(document)

        file = self._ingestion.store(
            incoming,
            project_id=project_id,
            uploaded_by=user_id,
            lineage_key=":".join(
                ("document", category.value, str(experiment_id), incoming.filename.lower())
            ),
            also=add_document,
        )
        document = documents[-1]  # there is one for each attempt to number the file
        logger.info("Document uploaded project=%s id=%s", project_id, document.id)
        return DocumentView(document, file, experiment and experiment.name)

    def reprocess(
        self, project_id: uuid.UUID, document_id: uuid.UUID, *, user_id: str
    ) -> DocumentDetailsView:
        """Read the original again. Decisions that were made are kept."""
        document = self.get(project_id, document_id).document
        with self._saving():
            queued = self._session.execute(
                update(Document)
                .where(
                    Document.id == document_id,
                    Document.verified_at.is_(None),
                    Document.status != DocumentStatus.PROCESSING,
                )
                .values(status=DocumentStatus.PROCESSING, failure_reason=None)
                .execution_options(synchronize_session=False)
            )
            if queued.rowcount:
                self._queue_processing(document_id, user_id)
                self._usage.add_reading(user_id)
            else:
                self._session.refresh(document)
                if document.verified:
                    raise ConflictError(
                        "document_verified",
                        "A verified methodology version cannot be reprocessed.",
                    )
        return self._fresh(project_id, document_id)

    def remove(
        self, project_id: uuid.UUID, document_id: uuid.UUID, *, user_id: str
    ) -> None:
        """Delete a document, its original, and everything that was taken from it.

        Column decisions made for a methodology go with it. The Transformation Log keeps
        what was decided.
        """
        view = self.get(project_id, document_id)
        file = view.file
        if view.run_count:
            raise ConflictError(
                "document_in_use", "Validation runs refer to this document."
            )
        # The database refuses too, for instance if a run was started just now.
        with transaction(
            self._session, "document_in_use", "Other records refer to this document."
        ):
            for statement in (
                delete(DocumentRequirement).where(
                    DocumentRequirement.document_id == document_id
                ),
                delete(DatasetMapping).where(DatasetMapping.document_id == document_id),
                delete(ResearchPassage).where(ResearchPassage.document_id == document_id),
                delete(Document).where(Document.id == document_id),
                delete(DocumentPassage).where(DocumentPassage.file_id == file.id),
                delete(ProjectFile).where(ProjectFile.id == file.id),
            ):
                self._session.execute(
                    statement.execution_options(synchronize_session=False)
                )
            self._record(
                ActivityType.DOCUMENT_DELETED, project_id, file.original_filename, user_id
            )
            # A job, so that the file goes even if it is in use or the server stops now.
            payload = {"storage_key": file.storage_key}
            self._jobs.add(self._session, DELETE_DOCUMENT_FILE, payload)
        logger.info("Document deleted project=%s id=%s", project_id, document_id)

    # Reviewing

    def add_requirement(
        self,
        project_id: uuid.UUID,
        document_id: uuid.UUID,
        *,
        kind: RequirementType,
        statement: str,
        user_id: str,
    ) -> DocumentDetailsView:
        with self._reviewing(project_id, document_id):
            self._require_room(document_id)
            existing = self._requirements(document_id)
            self._session.add(
                DocumentRequirement(
                    document_id=document_id,
                    position=max((r.position for r in existing), default=0) + 1,
                    kind=kind,
                    statement=statement,
                    interpretation=interpret(kind, statement),
                    # Written by the researcher, so it needs no second confirmation.
                    decision=RequirementDecision.CONFIRMED,
                    decided_by=user_id,
                    decided_at=utc_now(),
                )
            )
        return self._fresh(project_id, document_id)

    def decide_requirement(
        self,
        project_id: uuid.UUID,
        document_id: uuid.UUID,
        requirement_id: uuid.UUID,
        decision: RequirementDecision,
        *,
        user_id: str,
    ) -> DocumentDetailsView:
        with self._reviewing(project_id, document_id):
            requirement = self._session.get(DocumentRequirement, requirement_id)
            if requirement is None or requirement.document_id != document_id:
                raise NotFoundError(
                    "requirement_not_found", "This requirement does not exist."
                )
            is_decided = decision is not RequirementDecision.PENDING
            confirmed = RequirementDecision.CONFIRMED
            if decision is confirmed and requirement.decision is not confirmed:
                self._require_room(document_id)
            requirement.decision = decision
            requirement.decided_by = user_id if is_decided else None
            requirement.decided_at = utc_now() if is_decided else None
        return self._fresh(project_id, document_id)

    def verify(
        self, project_id: uuid.UUID, document_id: uuid.UUID, *, user_id: str
    ) -> DocumentDetailsView:
        """Allow confirmed requirements to be used, and lock this version."""
        with self._reviewing(project_id, document_id) as view:
            decisions = [r.decision for r in self._requirements(document_id)]
            if RequirementDecision.PENDING in decisions:
                raise ConflictError(
                    "undecided_requirements", "Decide on every requirement first."
                )
            if RequirementDecision.CONFIRMED not in decisions:
                raise ConflictError(
                    "no_confirmed_requirements", "Confirm at least one requirement first."
                )
            # Possible in documents from before there was a limit.
            count = decisions.count(RequirementDecision.CONFIRMED)
            if count > MAX_CONFIRMED_REQUIREMENTS:
                raise ConflictError(
                    "too_many_requirements",
                    f"{_LIMIT} Reject {count - MAX_CONFIRMED_REQUIREMENTS} first.",
                )
            view.document.status = DocumentStatus.PROCESSED
            view.document.verified_by = user_id
            view.document.verified_at = utc_now()
            subject = f"{view.file.original_filename} v{view.file.version}"
            self._record(ActivityType.METHODOLOGY_VERIFIED, project_id, subject, user_id)
        logger.info("Methodology verified project=%s id=%s", project_id, document_id)
        return self._fresh(project_id, document_id)

    # Processing, in a background job

    def process(self, document_id: uuid.UUID) -> None:
        document = self._session.get(Document, document_id)
        if document is None or document.status is not DocumentStatus.PROCESSING:
            return
        file = self._session.get_one(ProjectFile, document.file_id)
        storage_key = file.storage_key
        try:
            self._ingestion.process(file)
            with self._saving():
                self._settle(document, file)
        finally:
            self._session.rollback()
            exists = select(Document.id).where(Document.id == document_id)
            if self._session.scalar(exists) is None:
                # Deleted meanwhile. Windows can't delete a file while it is being read.
                self._discard(storage_key, document_id)

    def mark_failed(self, document_id: uuid.UUID, reason: str) -> None:
        """Without committing."""
        document = self._session.get(Document, document_id)
        if document and document.status is DocumentStatus.PROCESSING:
            document.status = DocumentStatus.FAILED
            document.failure_reason = reason

    def _settle(self, document: Document, file: ProjectFile) -> None:
        if file.processing_status is not ProcessingStatus.COMPLETED:
            self.mark_failed(
                document.id, file.processing_error or "The file could not be read."
            )
            return
        if document.category is DocumentCategory.METHODOLOGY:
            self._replace_suggestions(document.id, self._files.all_passages(file.id))
            document.status = DocumentStatus.NEEDS_REVIEW
        else:
            document.status = DocumentStatus.PROCESSED

    def _replace_suggestions(
        self, document_id: uuid.UUID, passages: Sequence[DocumentPassage]
    ) -> None:
        """Only suggestions that nobody has decided on may disappear."""
        suggestions = {
            (s.kind, s.statement.casefold()): s for s in suggest_requirements(passages)
        }
        last = 0
        for requirement in self._requirements(document_id):
            last = requirement.position
            key = (requirement.kind, requirement.statement.casefold())
            is_found = suggestions.pop(key, None) is not None
            if not is_found and requirement.decision is RequirementDecision.PENDING:
                self._session.delete(requirement)
        for position, suggestion in enumerate(suggestions.values(), start=last + 1):
            self._session.add(
                DocumentRequirement(
                    document_id=document_id,
                    position=position,
                    kind=suggestion.kind,
                    statement=suggestion.statement,
                    interpretation=interpret(suggestion.kind, suggestion.statement),
                    source=suggestion.source,
                    decision=RequirementDecision.PENDING,
                )
            )

    # Helpers

    def _queue_processing(self, document_id: uuid.UUID, user_id: str) -> None:
        payload = {"document_id": str(document_id)}
        self._jobs.add(self._session, PROCESS_DOCUMENT, payload, user_id=user_id)

    def _requirements(self, document_id: uuid.UUID) -> Sequence[DocumentRequirement]:
        return self._session.scalars(
            select(DocumentRequirement)
            .where(DocumentRequirement.document_id == document_id)
            .order_by(DocumentRequirement.position)
        ).all()

    def _require_room(self, document_id: uuid.UUID) -> None:
        """For one more. Only while the document is locked by ``_reviewing``."""
        count = self._session.scalar(
            select(func.count())
            .select_from(DocumentRequirement)
            .where(
                DocumentRequirement.document_id == document_id,
                DocumentRequirement.decision == RequirementDecision.CONFIRMED,
            )
        )
        if count >= MAX_CONFIRMED_REQUIREMENTS:
            raise ConflictError("too_many_requirements", f"{_LIMIT} Reject one first.")

    def _saving(self):
        return transaction(
            self._session,
            "edit_conflict",
            "The document changed at the same time. Try again.",
        )

    @contextmanager
    def _reviewing(
        self, project_id: uuid.UUID, document_id: uuid.UUID
    ) -> Iterator[DocumentView]:
        """The only way to change requirements: locks a document that is open for review.

        A no-op UPDATE is used because, unlike SELECT ... FOR UPDATE, it also locks on
        SQLite. It stops an edit slipping in during verification.
        """
        view = self.get(project_id, document_id)
        with self._saving():
            locked = self._session.execute(
                update(Document)
                .where(
                    Document.id == document_id,
                    Document.category == DocumentCategory.METHODOLOGY,
                    Document.status == DocumentStatus.NEEDS_REVIEW,
                )
                .values(status=DocumentStatus.NEEDS_REVIEW)
                .execution_options(synchronize_session=False)
            )
            if locked.rowcount != 1:
                raise ConflictError(
                    "not_open_for_review", "This document is not open for review."
                )
            # What was read before the lock may have changed since.
            self._session.expire_all()
            yield view

    def _fresh(
        self, project_id: uuid.UUID, document_id: uuid.UUID
    ) -> DocumentDetailsView:
        self._session.expire_all()
        return self.get(project_id, document_id)

    def _record(
        self, type: ActivityType, project_id: uuid.UUID, subject: str, user_id: str
    ) -> None:
        record_activity(
            self._session, project_id, type, subject=subject, user_id=user_id
        )

    def _discard(self, storage_key: str, document_id: uuid.UUID) -> None:
        try:
            self._storage.discard(storage_key)
        except FileNotFoundError:
            pass
        except OSError as error:
            logger.error(
                "Original not deleted document=%s error=%s",
                document_id, type(error).__name__,
            )


_WITH_FILE = (
    select(
        Document,
        ProjectFile,
        Experiment.name,
        select(func.count())
        .select_from(DatasetRun)
        .where(DatasetRun.document_id == Document.id)
        .correlate(Document)
        .scalar_subquery(),
    )
    .join(ProjectFile, ProjectFile.id == Document.file_id)
    .outerjoin(Experiment, Experiment.id == Document.experiment_id)
)


def register_document_jobs(
    jobs: JobQueue, storage: OriginalStorage, settings: Settings
) -> None:
    def service(session: Session) -> DocumentService:
        return DocumentService(session, storage, settings, jobs)

    def run(session: Session, payload: dict) -> None:
        service(session).process(uuid.UUID(payload["document_id"]))

    def on_failure(session: Session, payload: dict, failure: JobFailure) -> None:
        document_id = uuid.UUID(payload["document_id"])
        service(session).mark_failed(document_id, failure.message)

    jobs.register(PROCESS_DOCUMENT, JobKind(run, on_failure, lane="files"))

    def delete_file(session: Session, payload: dict) -> None:
        key = payload["storage_key"]
        query = select(ProjectFile.id).where(ProjectFile.storage_key == key)
        file_id = session.scalar(query)
        session.rollback()  # no transaction is open during the work
        if file_id:  # only if an old copy of the database was restored
            logger.error("Original kept, because it is in use file=%s", file_id)
            return

        def discard() -> None:
            with suppress(FileNotFoundError):  # deleted already
                storage.discard(key)

        discard_patiently(discard)

    def on_file_failure(session: Session, payload: dict, failure: JobFailure) -> None:
        # The daily cleanup tries again. The key consists of IDs.
        logger.error("Original not deleted key=%s", payload["storage_key"])

    jobs.register(DELETE_DOCUMENT_FILE, JobKind(delete_file, on_file_failure))
