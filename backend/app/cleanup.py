"""Deletes expired records once a day, and tries again to delete files that were in use.

Nothing here decides what has expired: the same rules keep expired records from being used.
"""

import logging
import uuid

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, sessionmaker

from app.accounts import limits
from app.accounts.service import delete_expired
from app.database.models import (
    AccountDevice,
    AccountEmail,
    AccountSession,
    Job,
    utc_now,
)
from app.dataset.versions import PROCESS_VERSION
from app.documents.service import DELETE_DOCUMENT_FILE
from app.jobs.queue import JobFailure, JobKind, JobQueue, delete_old_jobs
from app.project_brain.deletion import DELETE_PROJECT_FILES
from app.usage import delete_old_usage

# Log counts and error types only.
logger = logging.getLogger(__name__)

CLEAN_UP = "clean_up"
# How often to check whether today's cleanup exists.
CHECK_SECONDS = 60 * 60
_DAYS = uuid.UUID("5d0f3c1e-7a54-4c0b-9a39-2f6f0c4b8e17")


def schedule_cleanup(session_factory: sessionmaker[Session], jobs: JobQueue) -> bool:
    """Add today's cleanup, unless there is one. Return whether it was added.

    Its ID follows from the date, so the database refuses a second one, whichever server
    tries, and however often it restarts.
    """
    job_id = uuid.uuid5(_DAYS, utc_now().date().isoformat())
    try:
        with session_factory() as session:
            if session.get(Job, job_id):
                return False
            jobs.add(session, CLEAN_UP, {}, id=job_id)
            session.commit()
            return True
    except IntegrityError:  # another server was faster
        return False
    except Exception as error:  # the next check tries again
        logger.error("Cleanup not scheduled error=%s", type(error).__name__)
        return False


def clean_up(session: Session, jobs: JobQueue) -> None:
    """Each step is a transaction of its own. Doing it twice is harmless."""
    counts = {}
    for name, step in (
        ("sign_ups", lambda: delete_expired(session, AccountEmail)),
        ("sessions", lambda: delete_expired(session, AccountSession)),
        ("devices", lambda: delete_expired(session, AccountDevice)),
        ("attempts", lambda: limits.delete_old_attempts(session)),
        ("usage", lambda: delete_old_usage(session)),
        (
            "files_retried",
            lambda: jobs.retry_failed(
                # The last one may have left unfinished files, or not found the original.
                session, (DELETE_PROJECT_FILES, DELETE_DOCUMENT_FILE, PROCESS_VERSION)
            ),
        ),
        # After the step above, so that no file is forgotten.
        ("jobs", lambda: delete_old_jobs(session)),
    ):
        counts[name] = step()
        session.commit()
    logger.info("Cleaned up %s", " ".join(f"{k}={n}" for k, n in counts.items()))


def register_cleanup_jobs(jobs: JobQueue) -> None:
    def run(session: Session, payload: dict) -> None:
        clean_up(session, jobs)

    def on_failure(session: Session, payload: dict, failure: JobFailure) -> None:
        logger.error("Cleanup not finished error=%s", failure.code)

    jobs.register(CLEAN_UP, JobKind(run, on_failure))
