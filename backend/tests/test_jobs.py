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

    def add(self, user_id=None):
        with self.sessions() as session:
            payload = {"project": str(self.env.project_id)}
            job = self.queue.add(session, "rename", payload, user_id=user_id)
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


    def do_together(self, threads, expected, work=lambda: None):
        """Let two workers do all jobs, ``threads`` at the same time.

        Every job waits until that many are running, so they overlap however slow the
        computer is, and then ask for the next jobs at once. Returns who did each run.
        """
        runs = []
        together = threading.Barrier(threads, timeout=20)

        def wait_for_the_others():
            runs.append(threading.current_thread())
            work()
            together.wait()  # raises, and so fails the job, if they don't come

        def ended():
            with self.sessions() as session:
                statuses = set(session.scalars(select(Job.status)))
            # More runs than jobs is a mistake that would leave some waiting forever.
            return len(runs) > expected or statuses <= {
                JobStatus.COMPLETED,
                JobStatus.FAILED,
            }

        self.work = wait_for_the_others
        workers = [self.worker(threads=threads, poll_seconds=0.01) for _ in range(2)]
        for worker in workers:
            worker.start()
        wait_until(ended, seconds=60)
        together.abort()
        for worker in workers:
            worker.stop()
        return runs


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
    # Each worker has four threads, so both the threads of one and the two workers compete.
    runs = jobs.do_together(4, expected=20)
    # All are completed, so 20 runs mean one for each.
    assert len(runs) == 20
    with jobs.sessions() as session:
        jobs_now = session.execute(select(Job.status, Job.attempts)).all()
    assert jobs_now == [(JobStatus.COMPLETED, 1)] * 20


def test_each_lane_has_its_own_workers(jobs):
    done = []
    for lane in ("email", "files"):
        kind = JobKind(lambda *_, lane=lane: done.append(lane), lambda *_: None, lane)
        jobs.queue.register(lane, kind)
    with jobs.sessions() as session:
        for name in ("files", "email"):
            jobs.queue.add(session, name, {})
        session.commit()
    jobs.add()
    email = jobs.worker(lane="email")
    assert (email.run_next(), email.run_next()) == (True, False)
    assert (done, jobs.runs) == (["email"], 0)
    general = jobs.worker(lane="general")
    assert (general.run_next(), general.run_next()) == (True, False)
    assert (done, jobs.runs) == (["email"], 1)
    jobs.worker().run_next()  # without a lane, it does everything
    assert done == ["email", "files"]


def test_the_app_has_workers_for_every_kind_of_job(jobs):
    lanes = {name: kind.lane for name, kind in jobs.queue.kinds.items()}
    assert {n for n, lane in lanes.items() if lane == "email"} == {"send_account_email"}
    assert {n for n, lane in lanes.items() if lane == "files"} == {
        "process_document",
        "process_dataset_version",
    }
    assert {n for n, lane in lanes.items() if lane == "explanations"} == {
        "explain_findings"
    }
    with TestClient(jobs.env.app):
        names = [t.name for t in threading.enumerate() if t.name.startswith("job-")]
    assert sorted(names) == [
        f"job-{lane}-{n}"
        for lane in ("email", "explanations", "files", "general")
        for n in (1, 2)
    ]


def add_to_lanes(jobs, *lanes):
    """One job of Ana for each, which does nothing."""
    for lane in lanes:
        jobs.queue.register(lane, JobKind(lambda *_: None, lambda *_: None, lane))
    with jobs.sessions() as session:
        for lane in lanes:
            jobs.queue.add(session, lane, {}, user_id="ana")
        session.commit()


def test_a_long_job_does_not_block_other_lanes_for_the_same_user(jobs):
    jobs.add("ana")
    jobs.add("ana")
    lanes = ("email", "files", "explanations")
    add_to_lanes(jobs, *lanes)
    seen = []

    def work():
        if jobs.runs == 1:
            seen.extend(jobs.worker(lane=lane).run_next() for lane in lanes)
            seen.append(jobs.worker(lane="general").run_next())

    jobs.work = work
    jobs.worker(lane="general").run_next()
    assert seen == [True, True, True, False]


def test_turns_are_counted_in_each_lane(jobs):
    add_to_lanes(jobs, "files")
    jobs.worker(lane="files").run_next()
    anas, bens = jobs.add("ana"), jobs.add("ben")  # Ana had no turn in this lane yet
    jobs.worker(lane="general").run_next()
    assert jobs.get(anas).status is JobStatus.COMPLETED
    assert jobs.get(bens).status is JobStatus.QUEUED


def test_one_job_at_a_time_for_each_user(jobs):
    first, second = jobs.add("ana"), jobs.add("ana")
    bens = jobs.add("ben")
    other = jobs.worker()  # as if it were another server
    seen = []

    def work():
        if jobs.runs == 1:  # during Ana's first job
            seen.append(other.run_next())  # Ben's
            seen.append(other.run_next())  # only Ana's second is left
            seen.append(jobs.get(bens).status)
            seen.append(jobs.get(second).status)

    jobs.work = work
    worker = jobs.worker()
    worker.run_next()
    assert seen == [True, False, JobStatus.COMPLETED, JobStatus.QUEUED]
    assert jobs.get(first).status is JobStatus.COMPLETED
    assert worker.run_next() is True
    assert jobs.get(second).status is JobStatus.COMPLETED


def test_users_take_turns(jobs):
    owners = {jobs.add(user): user for user in ["ana"] * 4 + ["ben"] * 2 + ["cem"]}
    worker, order = jobs.worker(), []
    while worker.run_next():
        done = {job for job in owners if jobs.get(job).status is JobStatus.COMPLETED}
        [new] = done - {job for job, _ in order}
        order.append((new, owners[new]))
    assert [user for _, user in order] == ["ana", "ben", "cem", "ana", "ben", "ana", "ana"]
    # Everyone's own files keep their order.
    anas = [job for job, user in order if user == "ana"]
    assert anas == [job for job, user in owners.items() if user == "ana"]


def test_a_failed_job_was_a_turn_too(jobs):
    jobs.add("ana"), jobs.add("ana")
    bens = jobs.add("ben")
    jobs.work = raising(RuntimeError())
    worker = jobs.worker()
    worker.run_next(), worker.run_next()
    assert jobs.get(bens).status is JobStatus.FAILED


def test_an_interrupted_job_does_not_block_its_user(jobs):
    interrupted, waiting = jobs.add("ana"), jobs.add("ana")
    jobs.interrupt(interrupted)
    worker = jobs.worker()
    while worker.run_next():
        pass
    for job_id in (interrupted, waiting):
        assert jobs.get(job_id).status is JobStatus.COMPLETED


def test_many_workers_never_do_two_jobs_of_one_user(jobs):
    for n in range(24):
        jobs.add(f"user {n % 3}")
    clashes = []

    def work():
        with jobs.sessions() as session:
            running = session.scalars(
                select(Job.user_id).where(Job.status == JobStatus.RUNNING)
            ).all()
        if len(running) != len(set(running)):
            clashes.append(running)

    # One job of each of the three users at a time.
    runs = jobs.do_together(3, expected=24, work=work)
    assert clashes == []
    assert len(runs) == 24
    with jobs.sessions() as session:
        assert set(session.scalars(select(Job.status))) == {JobStatus.COMPLETED}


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
