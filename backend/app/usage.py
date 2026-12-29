"""How much each person, and everyone together, may use. The numbers are settings.

What is counted per hour or day is kept apart from projects, so that deleting a project
doesn't start the count again. Storage and projects are counted as they are now.
"""

import logging
import threading
import uuid
from collections import Counter
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import timedelta

from sqlalchemy import delete, func, select, update
from sqlalchemy.orm import Session

from app.config import MB, Settings
from app.database.models import (
    Dataset,
    ProjectFile,
    ProjectMember,
    Report,
    UsageEvent,
    UsageKind,
    UsageLock,
    utc_now,
)
from app.project_brain.errors import BrainError

logger = logging.getLogger(__name__)

_HOUR = timedelta(hours=1)
_DAY = timedelta(days=1)  # nothing is kept for longer


class LimitError(BrainError):
    """``status`` is 409 if something must be deleted first, 429 if waiting is enough, and
    503 if it is not up to this person.
    """

    def __init__(self, status: int, code: str, message: str):
        super().__init__(code, message)
        self.status = status


class UsageLimits:
    """Each method counts something, or refuses it with a LimitError.

    Call the ``add_`` methods last in the transaction that saves what is counted. Until it
    ends, they make everyone else wait, so that simultaneous requests can't exceed a limit
    together. The same goes for ``take_explanations``, which is called first.
    """

    def __init__(self, session: Session, settings: Settings):
        self._session = session
        self._settings = settings

    def add_project(self, user_id: str) -> None:
        """The project must already be in the session."""
        self._lock()
        count = self._session.scalar(
            select(func.count())
            .select_from(ProjectMember)
            .where(ProjectMember.user_id == user_id)
        )
        limit = self._settings.max_projects_per_user
        if count > limit:
            raise LimitError(
                409,
                "project_limit",
                f"You have reached the limit of {limit} projects. Delete one that you no "
                "longer need first.",
            )

    def check_upload(self, user_id: str, size_bytes: int) -> None:
        """Refuse a file before it is stored. ``add_upload`` is what counts."""
        self._check_storage(user_id, size_bytes)
        self._check_uploads(user_id)

    def add_upload(self, user_id: str, size_bytes: int) -> None:
        """The record of the file must already be in the session."""
        self._lock()
        self._check_storage(user_id, size_bytes, is_saved=True)
        self._check_uploads(user_id)
        self._add(UsageKind.UPLOAD, user_id)

    def add_reading(self, user_id: str) -> None:
        """Reading a file again takes as much work as a new one."""
        self._lock()
        self._check_uploads(user_id)
        self._add(UsageKind.UPLOAD, user_id)

    def add_rows(self, user_id: str, size_bytes: int, *, may_refuse: bool) -> None:
        """The prepared copy of a dataset, which must already be in the session."""
        self._lock()
        if may_refuse:
            self._check_storage(user_id, size_bytes, is_saved=True)

    def add_run(self, user_id: str) -> None:
        self._lock()
        self._check_analyses(user_id)
        self._add(UsageKind.ANALYSIS, user_id)

    def add_report(self, user_id: str) -> None:
        self._lock()
        self._check_storage(user_id, 1)  # its size is not known yet, but it is small
        self._check_analyses(user_id)
        self._add(UsageKind.ANALYSIS, user_id)

    def take_explanations(
        self, user_id: str, wanted: int, request_id: uuid.UUID
    ) -> int:
        """Return how many of the wanted findings may be explained now, at least one.

        Only these are counted, so the caller must ask Claude about no others.
        """
        self._lock()
        limit = self._settings.max_explained_findings_per_day
        left = max(limit - self._used(UsageKind.EXPLANATION, _DAY, user_id), 0)
        if left == 0:
            raise LimitError(
                429,
                "explanation_limit",
                f"You have reached the limit of {limit} explained findings per day. Try "
                "again later.",
            )
        count = min(wanted, left)
        total = self._settings.max_explained_findings_per_day_in_total
        left_in_total = max(total - self._used(UsageKind.EXPLANATION, _DAY), 0)
        if count > left_in_total:
            logger.error("Limit for everyone reached kind=explanation")
            count = left_in_total
        if count == 0:
            raise LimitError(
                503,
                "explanations_busy",
                "Too many explanations were requested on this site today. Try again "
                "later.",
            )
        self._add(UsageKind.EXPLANATION, user_id, count, id=request_id)
        return count

    def give_back_explanations(self, request_id: uuid.UUID, count: int) -> None:
        """For findings that Claude was never asked about, or could not be."""
        self._session.execute(
            update(UsageEvent)
            .where(UsageEvent.id == request_id)
            .values(amount=UsageEvent.amount - count)
            .execution_options(synchronize_session=False)
        )

    # Checks

    def _check_storage(
        self, user_id: str, size_bytes: int, *, is_saved: bool = False
    ) -> None:
        """``is_saved`` if the file is already among those that are counted."""
        own = size_bytes if is_saved else 0
        limit = self._settings.max_storage_bytes_per_user
        used = self._stored_bytes(user_id) - own
        if used + size_bytes > limit:
            raise LimitError(
                409,
                "storage_limit",
                f"There is not enough storage left: you use {_size(used)} of "
                f"{_size(limit)}. Delete documents or projects that you no longer need "
                "first.",
            )
        if self._stored_bytes() - own + size_bytes > self._settings.max_storage_bytes:
            logger.error("Limit for everyone reached kind=storage")
            raise LimitError(
                503,
                "storage_full",
                "TruSample can't store new files at the moment. Try again later.",
            )

    def _check_uploads(self, user_id: str) -> None:
        limit = self._settings.max_uploads_per_hour
        if self._used(UsageKind.UPLOAD, _HOUR, user_id) >= limit:
            raise LimitError(
                429,
                "upload_limit",
                f"You have reached the limit of {limit} files per hour. Try again later.",
            )

    def _check_analyses(self, user_id: str) -> None:
        limit = self._settings.max_runs_and_reports_per_hour
        if self._used(UsageKind.ANALYSIS, _HOUR, user_id) >= limit:
            raise LimitError(
                429,
                "analysis_limit",
                f"You have reached the limit of {limit} validation runs and reports per "
                "hour. Try again later.",
            )

    # Counting

    def _stored_bytes(self, user_id: str | None = None) -> int:
        """Of one person, or of everyone."""
        total = 0
        for size, owner in (
            (ProjectFile.size_bytes, ProjectFile.uploaded_by),
            (Dataset.rows_bytes, Dataset.created_by),
            (Report.size_bytes, Report.requested_by),
        ):
            query = select(func.coalesce(func.sum(size), 0))
            if user_id is not None:
                query = query.where(owner == user_id)
            total += int(self._session.scalar(query))
        return total

    def _used(
        self, kind: UsageKind, window: timedelta, user_id: str | None = None
    ) -> int:
        query = select(func.coalesce(func.sum(UsageEvent.amount), 0)).where(
            UsageEvent.kind == kind, UsageEvent.created_at > utc_now() - window
        )
        if user_id is not None:
            query = query.where(UsageEvent.user_id == user_id)
        return int(self._session.scalar(query))

    def _add(
        self,
        kind: UsageKind,
        user_id: str,
        amount: int = 1,
        id: uuid.UUID | None = None,
    ) -> None:
        self._session.add(
            UsageEvent(id=id or uuid.uuid4(), user_id=user_id, kind=kind, amount=amount)
        )

    def _lock(self) -> None:
        """Wait until nobody else is counting. The end of the transaction releases it."""
        # First, because it can wait for another request that would then wait for this one.
        self._session.flush()
        # A no-op UPDATE also locks on SQLite, unlike SELECT ... FOR UPDATE.
        locked = self._session.execute(
            update(UsageLock)
            .values(id=UsageLock.id)
            .execution_options(synchronize_session=False)
        )
        if not locked.rowcount:  # the migration adds it
            self._session.add(UsageLock(id=1))
            self._session.flush()
        delete_old_usage(self._session)


class SimultaneousReads:
    """Keeps one person from occupying every thread of this server with large answers."""

    def __init__(self, limit: int):
        self._limit = limit
        self._lock = threading.Lock()
        self._counts: Counter[str] = Counter()

    @contextmanager
    def one_more(self, user_id: str) -> Iterator[None]:
        with self._lock:
            if self._counts[user_id] >= self._limit:
                raise LimitError(
                    429,
                    "too_many_reads",
                    "You are opening too many tables at the same time. Try again.",
                )
            self._counts[user_id] += 1
        try:
            yield
        finally:
            with self._lock:
                self._counts[user_id] -= 1
                if not self._counts[user_id]:
                    del self._counts[user_id]


def delete_old_usage(session: Session) -> int:
    """Delete what no limit counts any more, without committing."""
    return session.execute(
        delete(UsageEvent)
        .where(UsageEvent.created_at < utc_now() - _DAY)
        .execution_options(synchronize_session=False)
    ).rowcount


def _size(size_bytes: int) -> str:
    if size_bytes >= 1024 * MB:
        return f"{size_bytes / (1024 * MB):.1f} GB".replace(".0 ", " ")
    return f"{size_bytes / MB:.0f} MB"
