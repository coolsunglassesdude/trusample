"""The kinds of background jobs, and how to add one."""

import uuid
from collections.abc import Callable, Collection
from dataclasses import dataclass
from datetime import timedelta
from typing import Literal

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.database.models import Job, JobStatus, utc_now

# Each lane has its own workers, so that slow files can't delay a password reset, and
# waiting for Claude delays neither a validation nor a deletion.
Lane = Literal["email", "files", "explanations", "general"]
# Long enough to look into a failure. Whatever a job was about has its own status.
_KEPT = timedelta(days=30)


@dataclass(frozen=True)
class JobFailure:
    """Why a job failed. Both are safe to show to the researcher."""

    code: str
    message: str


@dataclass(frozen=True)
class JobKind:
    # Does the work, and commits it. It may be started again after a server stopped
    # halfway, so doing it twice must be harmless. Keep transactions short: SQLite lets
    # only one thread write at a time.
    run: Callable[[Session, dict], None]
    # Marks the record that the job is about as failed. Must not commit.
    on_failure: Callable[[Session, dict, JobFailure], None]
    lane: Lane = "general"


class JobQueue:
    def __init__(self) -> None:
        self.kinds: dict[str, JobKind] = {}

    def register(self, name: str, kind: JobKind) -> None:
        """Do this while the application is being created."""
        if name in self.kinds:
            raise ValueError(f"Job kind {name!r} is already registered")
        self.kinds[name] = kind

    def add(
        self,
        session: Session,
        name: str,
        payload: dict,
        *,
        user_id: str | None = None,
        id: uuid.UUID | None = None,
    ) -> uuid.UUID:
        """Add a job without committing.

        Call it in the transaction that saves the record the job is about, so that
        neither can exist without the other. ``payload`` may hold IDs only.

        In each lane, jobs with the same ``user_id`` run one at a time, and users take
        turns. Give an ``id`` if the job may exist only once: the database refuses a
        second one.
        """
        if name not in self.kinds:
            raise ValueError(f"Job kind {name!r} is not registered")
        job = Job(id=id or uuid.uuid4(), kind=name, payload=payload, user_id=user_id)
        session.add(job)
        return job.id

    def retry_failed(self, session: Session, names: Collection[str]) -> int:
        """Replace the failed jobs of these kinds with new ones, without committing.

        New ones, because a server that was only frozen may still hold on to an old one.
        """
        is_failed = (Job.status == JobStatus.FAILED, Job.kind.in_(names))
        failed = session.execute(
            select(Job.id, Job.kind, Job.payload, Job.user_id).where(*is_failed)
        ).all()
        count = 0
        for job in failed:
            # Of simultaneous calls, only one deletes it.
            if session.execute(
                delete(Job)
                .where(Job.id == job.id, *is_failed)
                .execution_options(synchronize_session=False)
            ).rowcount:
                self.add(session, job.kind, job.payload, user_id=job.user_id)
                count += 1
        return count


def delete_old_jobs(session: Session) -> int:
    """Delete those that ended long ago, without committing. Return how many."""
    return session.execute(
        delete(Job)
        .where(
            Job.status.in_((JobStatus.COMPLETED, JobStatus.FAILED)),
            Job.finished_at < utc_now() - _KEPT,
        )
        .execution_options(synchronize_session=False)
    ).rowcount
