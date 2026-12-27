"""Background jobs. A sample kind of job renames a project."""

import subprocess
import sys
import threading
import time
import uuid
from datetime import timedelta
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select, update

from app.database.models import Job, JobStatus, Project, utc_now
from app.jobs.queue import JobFailure, JobKind
from app.jobs.worker import MAX_ATTEMPTS, JobWorker
from app.project_brain.errors import InvalidError


class Jobs:
    def __init__(self, env):
        self.env = env
        self.sessions = env.app.state.session_factory
        self.queue = env.app.state.jobs
        self.runs = 0
        self.work = lambda: None  # what happens in the middle of a job
        self.queue.register("rename", JobKind(self._run, self._on_failure))

    def _run(self, session, payload):
        self.runs += 1
        self.work()
        self._rename(session, payload, "done")
        session.commit()

    def _on_failure(self, session, payload, failure: JobFailure):
        self._rename(session, payload, f"{failure.code}: {failure.message}")

    @staticmethod
    def _rename(session, payload, name):
        session.get(Project, uuid.UUID(payload["project"])).name = name

    def add(self):
        with self.sessions() as session:
            job = self.queue.add(session, "rename", {"project": str(self.env.project_id)})
            session.commit()
        return job

    def worker(self, **options):
        return JobWorker(self.sessions, self.queue, **options)

    def get(self, job_id):
        with self.sessions() as session:
            return session.get(Job, job_id)

    def change(self, job_id, **values):
        with self.sessions() as session:
            session.execute(update(Job).where(Job.id == job_id).values(**values))
            session.commit()

    def interrupt(self, job_id, attempts=1):
        """Leave the job as a server that stopped during it would."""
        self.change(
            job_id,
            status=JobStatus.RUNNING,
            attempts=attempts,
            lease_expires_at=utc_now() - timedelta(seconds=1),
        )

    @property
    def project_name(self):
        with self.sessions() as session:
            return session.get(Project, self.env.project_id).name


@pytest.fixture
def jobs(env):
    return Jobs(env)


def wait_until(condition, seconds=10):
    deadline = time.monotonic() + seconds
    while not condition():
        assert time.monotonic() < deadline, "It took too long"
        time.sleep(0.02)


def raising(error):
    def work():
        raise error

    return work


def test_a_job_runs_once(jobs):
    job_id = jobs.add()
    assert (jobs.get(job_id).status, jobs.runs) == (JobStatus.QUEUED, 0)
    worker = jobs.worker()
    assert worker.run_next() is True
    job = jobs.get(job_id)
    assert (job.status, job.attempts, job.error_code) == (JobStatus.COMPLETED, 1, None)
    assert job.finished_at and job.lease_expires_at is None
    assert jobs.project_name == "done"
    assert worker.run_next() is False
    assert jobs.runs == 1


def test_a_job_is_saved_with_its_record_or_not_at_all(jobs):
    with jobs.sessions() as session:
        jobs.queue.add(session, "rename", {"project": str(jobs.env.project_id)})
        session.rollback()
    with jobs.sessions() as session:
        assert session.scalars(select(Job)).all() == []


def test_kinds_must_be_registered_once(jobs):
    with jobs.sessions() as session, pytest.raises(ValueError):
        jobs.queue.add(session, "other", {})
    with pytest.raises(ValueError):
        jobs.queue.register("rename", jobs.queue.kinds["rename"])


def test_unknown_kinds_are_left_for_a_server_that_knows_them(jobs):
    job_id = jobs.add()
    jobs.change(job_id, kind="newer")
    assert jobs.worker().run_next() is False
    assert jobs.get(job_id).status is JobStatus.QUEUED


@pytest.mark.parametrize(
    "error, name",
    [
        (InvalidError("no_table", "There is no table."), "no_table: There is no table."),
        (
            RuntimeError("secret compound"),
            "job_failed: This could not be completed. Try again.",
        ),
    ],
)
def test_a_failed_job_marks_its_record(jobs, caplog, error, name):
    job_id = jobs.add()
    jobs.work = raising(error)
    worker = jobs.worker()
    worker.run_next()
    job = jobs.get(job_id)
    assert (job.status, job.error_code) == (JobStatus.FAILED, name.split(":")[0])
    assert jobs.project_name == name
    assert "secret" not in caplog.text
    # It is not tried again: the same error would follow.
    assert worker.run_next() is False


def test_an_interrupted_job_is_started_again(jobs):
    job_id = jobs.add()
    jobs.interrupt(job_id)
    jobs.worker().run_next()
    job = jobs.get(job_id)
    assert (job.status, job.attempts) == (JobStatus.COMPLETED, 2)


def test_a_job_that_always_stops_the_server_is_given_up(jobs):
    job_id = jobs.add()
    jobs.interrupt(job_id, attempts=MAX_ATTEMPTS)
    jobs.worker().run_next()
    assert jobs.runs == 0
    assert jobs.get(job_id).status is JobStatus.FAILED
    assert jobs.project_name.startswith("job_interrupted: The server stopped")


def test_two_workers_never_share_a_job(jobs):
    for _ in range(20):
        jobs.add()
    lock, active, most = threading.Lock(), [], []

    def work():
        with lock:
            active.append(1)
            most.append(len(active))
        time.sleep(0.02)
        with lock:
            active.pop()

    jobs.work = work
    workers = [jobs.worker(threads=2, poll_seconds=0.01) for _ in range(2)]
    for worker in workers:
        worker.start()

    def finished():
        with jobs.sessions() as session:
            statuses = session.scalars(select(Job.status)).all()
        return statuses.count(JobStatus.COMPLETED) == 20

    wait_until(finished)
    for worker in workers:
        worker.stop()
    assert jobs.runs == 20
    assert max(most) > 1  # they did work at the same time


def test_a_long_job_keeps_its_lease(jobs):
    job_id = jobs.add()
    other = jobs.worker()  # as if it were another server
    seen = []

    def work():
        time.sleep(1.2)  # longer than the lease
        seen.append(other.run_next())

    jobs.work = work
    jobs.worker(lease_seconds=0.6).run_next()
    assert seen == [False]
    assert (jobs.runs, jobs.get(job_id).attempts) == (1, 1)


def test_a_worker_does_not_restart_its_own_job_after_the_computer_slept(jobs):
    job_id = jobs.add()
    worker = jobs.worker()
    seen = []

    def work():
        jobs.change(job_id, lease_expires_at=utc_now() - timedelta(hours=1))
        seen.append(worker.run_next())

    jobs.work = work
    worker.run_next()
    assert seen == [False]
    assert jobs.get(job_id).status is JobStatus.COMPLETED


def test_a_worker_that_lost_its_job_does_not_overwrite_the_result(jobs):
    job_id = jobs.add()

    def work():
        jobs.change(job_id, attempts=2)  # another server has taken it over
        raise RuntimeError

    jobs.work = work
    jobs.worker().run_next()
    assert jobs.get(job_id).status is JobStatus.RUNNING
    assert jobs.project_name == "Plants"


def test_workers_survive_a_database_error(jobs, caplog):
    worker = jobs.worker(poll_seconds=0.01)
    claim, calls = worker._claim, []

    def unreliable():
        calls.append(1)
        if len(calls) == 1:
            worker._stopping.wait = lambda _seconds: time.sleep(0.01)
            raise RuntimeError("secret")
        return claim()

    worker._claim = unreliable
    job_id = jobs.add()
    worker.start()
    wait_until(lambda: jobs.get(job_id).status is JobStatus.COMPLETED)
    worker.stop()
    assert "Job worker error=RuntimeError" in caplog.text
    assert "secret" not in caplog.text


def test_the_app_runs_jobs_while_it_is_open(jobs):
    job_id = jobs.add()
    with TestClient(jobs.env.app):
        wait_until(lambda: jobs.get(job_id).status is JobStatus.COMPLETED)
    assert not [t for t in threading.enumerate() if t.name.startswith("job-")]
    late = jobs.add()
    time.sleep(0.6)
    assert jobs.get(late).status is JobStatus.QUEUED


_CRASHING_SERVER = """
import os, sys
from sqlalchemy.orm import sessionmaker
from app.database.connection import create_db_engine
from app.jobs.queue import JobKind, JobQueue
from app.jobs.worker import JobWorker

queue = JobQueue()
queue.register("rename", JobKind(lambda *_: os._exit(7), lambda *_: None))
sessions = sessionmaker(create_db_engine(sys.argv[1]))
JobWorker(sessions, queue, lease_seconds=1).run_next()
"""


def test_a_job_survives_a_real_crash(jobs):
    job_id = jobs.add()
    crashed = subprocess.run(
        [sys.executable, "-c", _CRASHING_SERVER, jobs.env.settings.database_url],
        cwd=Path(__file__).parents[1],
        timeout=60,
    )
    assert crashed.returncode == 7
    assert jobs.get(job_id).status is JobStatus.RUNNING

    with TestClient(jobs.env.app):  # the server starts again
        wait_until(lambda: jobs.get(job_id).status is JobStatus.COMPLETED)
    assert (jobs.get(job_id).attempts, jobs.project_name) == (2, "done")
