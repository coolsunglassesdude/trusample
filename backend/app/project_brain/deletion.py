"""Deleting a project with everything in it."""

import logging
import time
import uuid
from collections.abc import Callable

from sqlalchemy import ColumnElement, Table, delete, select
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session

from app.database.busy import is_deadlock
from app.database.models import Base, Project
from app.database.numbers import retire_numbers
from app.ingestion.storage import OriginalStorage
from app.jobs.queue import JobFailure, JobKind, JobQueue
from app.project_brain.errors import ConflictError
from app.project_brain.transactions import transaction

# Log IDs only: names may be sensitive.
logger = logging.getLogger(__name__)

DELETE_PROJECT_FILES = "delete_project_files"
_ATTEMPTS = 3
_DEADLOCK_ATTEMPTS = 6  # with several uploads at once, three were not always enough
# Windows can't delete a file that is being read, such as by a job or a download.
_FILE_WAITS = (0.5, 1, 2, 4, 8)


class ProjectDeletionService:
    def __init__(self, session: Session, jobs: JobQueue):
        self._session = session
        self._jobs = jobs

    def delete(self, project_id: uuid.UUID) -> None:
        """Delete all records, or none, and queue the deletion of the files.

        The caller must already have checked access to the project. Jobs that still work
        on it find nothing to save their result to.
        """
        conflicts = deadlocks = 0
        while True:
            try:
                with transaction(
                    self._session,
                    "project_in_use",
                    "Something was added to this project just now. Try again.",
                ):
                    self.delete_records(project_id)
                break
            except ConflictError:
                conflicts += 1
                if conflicts == _ATTEMPTS:
                    raise
            except OperationalError as error:  # such as a simultaneous upload
                deadlocks += 1
                if deadlocks == _DEADLOCK_ATTEMPTS or not is_deadlock(error):
                    raise
        logger.info("Project deleted id=%s", project_id)

    def delete_records(self, project_id: uuid.UUID) -> None:
        """The same without committing, as a part of the caller's transaction."""
        retire_numbers(self._session, project_id)
        for table, is_owned in reversed(_owned_rows(project_id).items()):
            self._session.execute(delete(table).where(is_owned))
        payload = {"project_id": str(project_id)}
        self._jobs.add(self._session, DELETE_PROJECT_FILES, payload)


def _owned_rows(project_id: uuid.UUID) -> dict[Table, ColumnElement[bool]]:
    """Which rows of which tables belong to a project. Parents come first.

    Found by following the foreign keys, so that no table can be forgotten. Only those
    that are always filled in count: the others may be empty for a row of the project.
    """
    owned = {Project.__table__: Project.__table__.c.id == project_id}
    for table in Base.metadata.sorted_tables:
        parents = {
            key.column.table: key
            for key in table.foreign_keys
            if key.column.table in owned and not key.parent.nullable
        }
        if table in owned or not parents:
            continue
        # The project itself if possible, because that needs no other table.
        parent = next((p for p in owned if p in parents))
        key = parents[parent]
        owned[table] = key.parent.in_(select(key.column).where(owned[parent]))
    return owned


def discard_patiently(discard: Callable[[], None]) -> None:
    """Try for a while, because the file may be in use. ``discard`` may be repeated."""
    for wait in _FILE_WAITS:
        try:
            return discard()
        except OSError:
            time.sleep(wait)
    discard()


def register_project_jobs(jobs: JobQueue, storage: OriginalStorage) -> None:
    def run(session: Session, payload: dict) -> None:
        project_id = uuid.UUID(payload["project_id"])
        is_there = session.get(Project, project_id) is not None
        session.rollback()  # no transaction is open during the work
        if is_there:  # only if an old copy of the database was restored
            logger.error("Files kept, because the project exists id=%s", project_id)
            return
        # All files of a project are stored in a folder named after it.
        discard_patiently(lambda: storage.discard_folder(str(project_id)))

    def on_failure(session: Session, payload: dict, failure: JobFailure) -> None:
        # Nothing shows the project any more. The daily cleanup tries again.
        logger.error("Files not deleted project=%s", payload["project_id"])

    jobs.register(DELETE_PROJECT_FILES, JobKind(run, on_failure))
