"""Runs queued jobs in background threads.

Several servers can share one database. A job is started by whoever claims it first, and
the claim is a lease that is renewed during the work. When a server stops, its leases run
out and its jobs are started again.
"""

import logging
import threading
import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import timedelta

from sqlalchemy import and_, exists, func, or_, select, update
from sqlalchemy.orm import Session, aliased, sessionmaker

from app.database.models import Job, JobStatus, utc_now
from app.jobs.queue import JobFailure, JobQueue, Lane
from app.project_brain.errors import BrainError

# Log IDs, codes and exception types only: messages may hold research content.
logger = logging.getLogger(__name__)

# A job that stops the server every time must not be started forever.
MAX_ATTEMPTS = 3
_INTERRUPTED = JobFailure(
    "job_interrupted", "The server stopped before this was finished. Try again."
)
_FAILED = JobFailure("job_failed", "This could not be completed. Try again.")


@dataclass(frozen=True)
class _Claim:
    id: uuid.UUID
    kind: str
    payload: dict
    attempt: int  # also proves that the claim is still ours


class JobWorker:
    """Does the jobs of one lane, or of all lanes."""

    def __init__(
        self,
        session_factory: sessionmaker[Session],
        queue: JobQueue,
        *,
        lane: Lane | None = None,
        threads: int = 1,
        poll_seconds: float = 0.5,
        lease_seconds: float = 60,
    ):
        self._session_factory = session_factory
        self._queue = queue
        self._lane = lane
        self._poll_seconds = poll_seconds
        self._lease = timedelta(seconds=lease_seconds)
        self._stopping = threading.Event()
        self._lock = threading.Lock()
        # A lease can also run out because the computer slept. This process still knows.
        self._active: set[uuid.UUID] = set()
        self._threads = [
            # Daemon threads, so that a long job can't keep the server from stopping.
            threading.Thread(
                target=self._loop, name=f"job-{lane or 'worker'}-{n}", daemon=True
            )
            for n in range(1, threads + 1)
        ]

    def start(self) -> None:
        for thread in self._threads:
            thread.start()

    def stop(self, timeout_seconds: float = 10) -> None:
        """Start no more jobs, and give running ones a moment to finish."""
        self._stopping.set()
        deadline = utc_now() + timedelta(seconds=timeout_seconds)
        for thread in self._threads:
            thread.join(max(0, (deadline - utc_now()).total_seconds()))

    def run_next(self) -> bool:
        """Do one job, if any is waiting. Return whether there was one."""
        claim = self._claim()
        if claim is None:
            return False
        try:
            if claim.attempt > MAX_ATTEMPTS:
                self._fail(claim, _INTERRUPTED)
            else:
                self._run(claim)
        finally:
            with self._lock:
                self._active.discard(claim.id)
        return True

    def _loop(self) -> None:
        while not self._stopping.is_set():
            wait = self._poll_seconds
            try:
                if self.run_next():
                    continue
            except Exception as error:  # such as a database that can't be reached
                logger.error("Job worker error=%s", type(error).__name__)
                wait = max(wait, 5)
            self._stopping.wait(wait)

    def _claim(self) -> _Claim | None:
        kinds = [
            name
            for name, kind in self._queue.kinds.items()
            if self._lane in (None, kind.lane)
        ]
        if not kinds:
            return None
        # One thread at a time; the UPDATE settles races with other servers.
        with self._lock, self._session_factory() as session:
            while True:
                now = utc_now()
                is_waiting = or_(
                    Job.status == JobStatus.QUEUED,
                    and_(Job.status == JobStatus.RUNNING, Job.lease_expires_at < now),
                )
                # Both are empty for jobs without a user. Only this lane counts: someone
                # whose explanations take long can still upload and validate.
                other = aliased(Job)
                is_users_turn = ~exists().where(
                    other.user_id == Job.user_id,
                    other.kind.in_(kinds),
                    other.status == JobStatus.RUNNING,
                    or_(
                        other.lease_expires_at >= now, other.id.in_(list(self._active))
                    ),
                )
                last_turn = (
                    select(func.max(other.finished_at))
                    .where(other.user_id == Job.user_id, other.kind.in_(kinds))
                    .scalar_subquery()
                )
                job = session.execute(
                    select(Job.id, Job.kind, Job.payload, Job.attempts)
                    .where(
                        is_waiting,
                        is_users_turn,
                        Job.kind.in_(kinds),
                        Job.id.not_in(list(self._active)),
                    )
                    # Whoever has waited longest since their last turn, and the oldest job
                    # of theirs. Databases disagree on where NULL belongs.
                    .order_by(
                        last_turn.is_not(None), last_turn, Job.created_at, Job.id
                    )
                    .limit(1)
                ).one_or_none()
                if job is None:
                    return None
                attempt = job.attempts + 1
                claimed = session.execute(
                    update(Job)
                    .where(
                        Job.id == job.id,
                        Job.attempts == job.attempts,
                        is_waiting,
                        is_users_turn,
                    )
                    .values(
                        status=JobStatus.RUNNING,
                        attempts=attempt,
                        lease_expires_at=now + self._lease,
                    )
                    .execution_options(synchronize_session=False)
                )
                session.commit()
                if claimed.rowcount == 1:
                    self._active.add(job.id)
                    return _Claim(job.id, job.kind, job.payload, attempt)

    def _run(self, claim: _Claim) -> None:
        logger.info(
            "Job started id=%s kind=%s attempt=%d", claim.id, claim.kind, claim.attempt
        )
        try:
            with self._renewed(claim), self._session_factory() as session:
                self._queue.kinds[claim.kind].run(session, claim.payload)
        except Exception as error:
            logger.warning(
                "Job failed id=%s kind=%s error=%s",
                claim.id,
                claim.kind,
                type(error).__name__,
            )
            is_known = isinstance(error, BrainError)
            self._fail(
                claim, JobFailure(error.code, error.message) if is_known else _FAILED
            )
            return
        with self._session_factory() as session:
            if self._finish(session, claim, JobStatus.COMPLETED):
                session.commit()
                logger.info("Job completed id=%s kind=%s", claim.id, claim.kind)

    def _fail(self, claim: _Claim, failure: JobFailure) -> None:
        """Mark the job and the record it is about as failed, both or neither.

        If that is impossible now, the lease runs out and it is tried again.
        """
        with self._session_factory() as session:
            if self._finish(session, claim, JobStatus.FAILED, failure.code):
                self._queue.kinds[claim.kind].on_failure(session, claim.payload, failure)
                session.commit()

    @staticmethod
    def _finish(
        session: Session, claim: _Claim, status: JobStatus, error_code: str | None = None
    ) -> bool:
        """Return False if another server has taken the job over."""
        result = session.execute(
            update(Job)
            .where(_is_ours(claim))
            .values(
                status=status,
                error_code=error_code,
                lease_expires_at=None,
                finished_at=utc_now(),
            )
        )
        return result.rowcount == 1

    @contextmanager
    def _renewed(self, claim: _Claim) -> Iterator[None]:
        """Keep the lease from running out during the work."""
        done = threading.Event()

        def renew() -> None:
            while not done.wait(self._lease.total_seconds() / 4):
                try:
                    with self._session_factory() as session:
                        session.execute(
                            update(Job)
                            .where(_is_ours(claim))
                            .values(lease_expires_at=utc_now() + self._lease)
                        )
                        session.commit()
                except Exception as error:  # the next attempt is still in time
                    logger.warning(
                        "Lease not renewed id=%s error=%s", claim.id, type(error).__name__
                    )

        thread = threading.Thread(target=renew, name="job-lease", daemon=True)
        thread.start()
        try:
            yield
        finally:
            done.set()
            thread.join()


def _is_ours(claim: _Claim):
    return and_(
        Job.id == claim.id,
        Job.status == JobStatus.RUNNING,
        Job.attempts == claim.attempt,
    )
