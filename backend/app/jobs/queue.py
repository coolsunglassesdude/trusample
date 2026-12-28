"""The kinds of background jobs, and how to add one."""

import uuid
from collections.abc import Callable
from dataclasses import dataclass
from typing import Literal

from sqlalchemy.orm import Session

from app.database.models import Job

# Each lane has its own workers, so that slow files can't delay a password reset.
Lane = Literal["email", "files", "general"]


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
    ) -> uuid.UUID:
        """Add a job without committing.

        Call it in the transaction that saves the record the job is about, so that
        neither can exist without the other. ``payload`` may hold IDs only.

        Jobs with the same ``user_id`` run one at a time, and users take turns.
        """
        if name not in self.kinds:
            raise ValueError(f"Job kind {name!r} is not registered")
        job = Job(id=uuid.uuid4(), kind=name, payload=payload, user_id=user_id)
        session.add(job)
        return job.id
