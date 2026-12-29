"""The daily cleanup: what it deletes, what it never touches, and that it runs once."""

import threading
import time
import uuid
from datetime import timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import event, select
from test_jobs import wait_until
from test_v1_account_deletion import everything, person
from test_v1_accounts import ANA, accounts, fast, make_accounts  # noqa: F401
from test_v1_datasets import at_once
from test_v1_documents import Brain

from app import cleanup
from app.database.models import (
    AccountAttempt,
    AccountDevice,
    AccountEmail,
    AccountEmailKind,
    AccountSession,
    Job,
    JobStatus,
    Project,
    ProjectFile,
    UsageEvent,
    UsageKind,
    utc_now,
)
from app.jobs.worker import JobWorker
from app.main import create_app
from app.project_brain import deletion


class Cleaning(Brain):
    def __init__(self, env):
        super().__init__(env)
        self.queue = env.app.state.jobs

    def schedule(self):
        return cleanup.schedule_cleanup(self.sessions, self.queue)

    def clean(self):
        with self.sessions() as session:
            cleanup.clean_up(session, self.queue)

    def jobs(self, kind=None):
        with self.sessions() as session:
            jobs = session.scalars(select(Job).order_by(Job.created_at)).all()
        return [j for j in jobs if kind in (None, j.kind)]


@pytest.fixture
def lab(env, monkeypatch):
    monkeypatch.setattr(deletion, "_FILE_WAITS", (0, 0))
    return Cleaning(env)


@pytest.fixture
def day(monkeypatch):
    """Lets days pass for the schedule."""
    state = {"days": 0}
    monkeypatch.setattr(
        cleanup, "utc_now", lambda: utc_now() + timedelta(days=state["days"])
    )
    return state


# What is deleted


def test_only_expired_records_are_deleted(accounts):  # noqa: F811
    """A record on each side of every limit, a minute apart."""
    ana = person(accounts, ANA)
    account_id = uuid.UUID(ana.id)
    now, minute = utc_now(), timedelta(minutes=1)
    with accounts.sessions() as session:
        for old in (True, False):
            name, past = ("old", minute) if old else ("new", -minute)
            session.add_all([
                AccountEmail(
                    kind=AccountEmailKind.CONFIRM, email=f"{name}@example.org",
                    name=name, password_hash="x",
                    created_at=now - timedelta(days=7) - past,
                    expires_at=now - minute,  # a new link can still be sent
                ),
                AccountSession(
                    token_hash=name, account_id=account_id,
                    created_at=now - timedelta(days=90), expires_at=now - past,
                ),
                AccountDevice(
                    token_hash=name, account_id=account_id,
                    created_at=now - timedelta(days=900), expires_at=now - past,
                ),
                AccountAttempt(
                    key=name, created_at=now - timedelta(hours=1) - past
                ),
                UsageEvent(
                    user_id=name, kind=UsageKind.UPLOAD, amount=1,
                    created_at=now - timedelta(days=1) - past,
                ),
            ])  # fmt: skip
        session.commit()
    rows, files = everything(accounts.env)

    lab = Cleaning(accounts.env)
    lab.clean()
    left, files_left = everything(accounts.env)
    gone = {t: set(rows[t]) - set(left[t]) for t in rows if rows[t] != left[t]}
    assert set(gone) == {
        "account_emails", "account_sessions", "account_devices", "account_attempts",
        "usage_events",
    }  # fmt: skip
    for table, records in gone.items():
        assert len(records) == 1, table
        assert "old" in str(records), table
        assert len(left[table]) == len(rows[table]) - 1
        assert "'new" in str(left[table]), table
    assert files_left == files
    assert ana.account()["email"] == ANA  # still signed in
    lab.clean()  # again changes nothing
    assert everything(accounts.env) == (left, files)


def test_only_jobs_that_ended_long_ago_are_deleted(lab):
    lab.upload()
    now, month, minute = utc_now(), timedelta(days=30), timedelta(minutes=1)
    with lab.sessions() as session:
        for name, status, finished in (
            ("old", JobStatus.COMPLETED, now - month - minute),
            ("old", JobStatus.FAILED, now - month - minute),
            ("recent", JobStatus.COMPLETED, now - month + minute),
            ("recent", JobStatus.FAILED, now - month + minute),
            ("waiting", JobStatus.QUEUED, None),
            ("working", JobStatus.RUNNING, None),
        ):
            session.add(
                Job(
                    kind="read_document", payload={"name": name}, status=status,
                    created_at=now - 3 * month, finished_at=finished,
                    lease_expires_at=now + month if status is JobStatus.RUNNING else None,
                )
            )  # fmt: skip
        session.commit()
    lab.clean()
    names = sorted(j.payload["name"] for j in lab.jobs() if "name" in j.payload)
    assert names == ["recent", "recent", "waiting", "working"]


def test_an_old_failed_file_deletion_is_tried_again_not_forgotten(lab):
    long_ago = utc_now() - timedelta(days=90)
    with lab.sessions() as session:
        payload = {"project_id": str(uuid.uuid4())}
        session.add(
            Job(
                kind=deletion.DELETE_PROJECT_FILES, payload=payload,
                status=JobStatus.FAILED, created_at=long_ago, finished_at=long_ago,
            )
        )  # fmt: skip
        session.commit()
    lab.clean()
    [job] = lab.jobs(deletion.DELETE_PROJECT_FILES)
    assert (job.status, job.payload) == (JobStatus.QUEUED, payload)


def test_a_sign_up_can_still_be_confirmed_after_a_cleanup(accounts):  # noqa: F811
    accounts.sign_up()
    accounts.work()
    accounts.change(AccountEmail, created_at=utc_now() - timedelta(days=6, hours=23))
    Cleaning(accounts.env).clean()
    accounts.post("resend-verification", email=ANA)
    accounts.confirm(accounts.link())
    accounts.sign_in()


def test_logs_only_have_counts(accounts, caplog):  # noqa: F811
    accounts.sign_up()
    accounts.change(AccountEmail, created_at=utc_now() - timedelta(days=8))
    caplog.set_level("INFO")
    Cleaning(accounts.env).clean()
    assert (
        "Cleaned up sign_ups=1 sessions=0 devices=0 attempts=0 usage=0 files_retried=0"
        in caplog.text
    )
    assert ANA not in caplog.text


# Once a day


def test_it_is_scheduled_once_a_day(lab, day):
    assert [lab.schedule() for _ in range(3)] == [True, False, False]
    lab.work()
    assert not lab.schedule()  # also after it is done
    day["days"] = 1
    assert [lab.schedule() for _ in range(2)] == [True, False]
    assert len(lab.jobs("clean_up")) == 2
    lab.work()
    assert {j.status for j in lab.jobs("clean_up")} == {JobStatus.COMPLETED}


def test_many_servers_schedule_it_only_once(lab, day):
    servers = [create_app(lab.env.settings) for _ in range(3)]
    waiting = servers * 3

    def schedule():
        state = waiting.pop().state
        return cleanup.schedule_cleanup(state.session_factory, state.jobs)

    for days in range(5):
        day["days"] = days
        waiting = servers * 3
        assert sorted(at_once(9, schedule)) == [False] * 8 + [True]
        assert len(lab.jobs("clean_up")) == days + 1
    for server in servers:
        server.state.engine.dispose()


def test_many_servers_do_it_only_once(lab, monkeypatch):
    real, done = cleanup.clean_up, []
    monkeypatch.setattr(
        cleanup, "clean_up", lambda *a: (done.append(1), time.sleep(0.2), real(*a))
    )
    lab.schedule()
    workers = [JobWorker(lab.sessions, lab.queue) for _ in range(4)]
    waiting = list(workers)
    assert sorted(at_once(4, lambda: waiting.pop().run_next())) == [False] * 3 + [True]
    assert done == [1]


def test_a_cleanup_that_was_interrupted_is_done_again(lab):
    lab.schedule()
    [job] = lab.jobs("clean_up")
    with lab.sessions() as session:  # as a server leaves it that stopped
        job = session.get(Job, job.id)
        job.status, job.attempts = JobStatus.RUNNING, 1
        job.lease_expires_at = utc_now() - timedelta(seconds=1)
        session.commit()
    assert not lab.schedule()
    lab.work()
    [job] = lab.jobs("clean_up")
    assert (job.status, job.attempts) == (JobStatus.COMPLETED, 2)


def test_a_failed_cleanup_is_made_up_for_the_next_day(lab, day, monkeypatch, caplog):
    def fail(_session):
        raise RuntimeError("secret detail")

    with lab.sessions() as session:
        old = utc_now() - timedelta(days=2)
        session.add(UsageEvent(user_id="u", kind=UsageKind.UPLOAD, amount=1, created_at=old))
        session.commit()
    with monkeypatch.context() as patch:
        patch.setattr(cleanup, "delete_old_usage", fail)
        lab.schedule()
        lab.work()
    assert lab.jobs("clean_up")[0].status is JobStatus.FAILED
    assert lab.count(UsageEvent) == 1
    assert "secret detail" not in caplog.text
    day["days"] = 1
    lab.schedule()
    lab.work()
    assert lab.count(UsageEvent) == 0


def test_the_schedule_survives_a_database_that_fails(lab, monkeypatch, caplog):
    def fail():
        raise RuntimeError("secret detail")

    assert not cleanup.schedule_cleanup(fail, lab.queue)
    assert "Cleanup not scheduled error=RuntimeError" in caplog.text
    assert "secret detail" not in caplog.text


def test_the_app_cleans_up_when_it_starts_and_keeps_checking(lab, day, monkeypatch):
    monkeypatch.setattr("app.main.CHECK_SECONDS", 0.1)

    def done():
        jobs = lab.jobs("clean_up")
        return len(jobs) if all(j.status is JobStatus.COMPLETED for j in jobs) else 0

    with TestClient(lab.env.app):
        wait_until(lambda: done() == 1)
        time.sleep(0.5)  # several checks
        assert len(lab.jobs("clean_up")) == 1
        day["days"] = 1
        wait_until(lambda: done() == 2)
    with TestClient(create_app(lab.env.settings)) as restarted:
        time.sleep(0.5)
        restarted.app.state.engine.dispose()
    assert len(lab.jobs("clean_up")) == 2
    assert not [t for t in threading.enumerate() if t.name.startswith("job-")]


# Files that could not be deleted


@pytest.fixture
def stuck(lab, monkeypatch):
    """Files that are in use until ``free`` is set."""
    storage, state = lab.env.app.state.storage, {"free": False}
    for name in ("discard", "discard_folder"):
        real = getattr(storage, name)

        def discard(key, real=real):
            if not state["free"]:
                raise PermissionError
            real(key)

        monkeypatch.setattr(storage, name, discard)
    return state


@pytest.mark.parametrize("what", ["project", "document"])
def test_files_in_use_are_deleted_on_a_later_day(lab, day, stuck, what, caplog):
    document = lab.processed()
    kind = f"delete_{what}_file" + ("s" if what == "project" else "")
    if what == "project":
        lab.call("DELETE", lab.project, 204)
    else:
        lab.on(document, "DELETE", status=204)
    lab.work()
    for days in range(3):
        [job] = lab.jobs(kind)  # one at a time, however often it fails
        assert job.status is JobStatus.FAILED
        assert len(lab.env.stored_files()) == 1
        assert "not deleted" in caplog.text
        assert "plan.txt" not in caplog.text
        day["days"] = days
        stuck["free"] = days == 2
        lab.schedule()
        lab.work()
    [job] = lab.jobs(kind)
    assert job.status is JobStatus.COMPLETED
    assert lab.env.stored_files() == []


def test_simultaneous_cleanups_retry_a_file_once(lab, stuck):
    lab.processed()
    lab.call("DELETE", lab.project, 204)
    lab.work()
    [failed] = lab.jobs("delete_project_files")
    both = threading.Barrier(2, timeout=10)

    def meet(_connection, _cursor, statement, *_rest):
        if statement.startswith("DELETE FROM jobs"):
            both.wait()  # both have found the failed job before either replaces it

    engine = lab.env.app.state.engine
    event.listen(engine, "before_cursor_execute", meet)
    at_once(2, lab.clean)
    event.remove(engine, "before_cursor_execute", meet)
    [again] = lab.jobs("delete_project_files")
    assert (again.status, again.payload) == (JobStatus.QUEUED, failed.payload)
    assert again.id != failed.id


def test_other_failed_jobs_are_not_repeated(lab, monkeypatch):
    """Such as explanations, which cost money and show their failure."""
    lab.upload()
    monkeypatch.setattr(
        "app.documents.service.DocumentService.process", lambda *_: 1 / 0
    )
    lab.work()
    before = [(j.id, j.status) for j in lab.jobs()]
    assert before[0][1] is JobStatus.FAILED
    lab.clean()
    assert [(j.id, j.status) for j in lab.jobs()] == before


def test_files_of_what_exists_are_never_deleted(lab, caplog):
    """The database could be an older copy that was restored."""
    lab.processed()
    with lab.sessions() as session:
        [key] = session.scalars(select(ProjectFile.storage_key))
        lab.queue.add(session, "delete_document_file", {"storage_key": key})
        payload = {"project_id": str(lab.env.project_id)}
        lab.queue.add(session, "delete_project_files", payload)
        session.commit()
    lab.work()
    assert len(lab.env.stored_files()) == 1
    assert "Original kept" in caplog.text
    assert "Files kept" in caplog.text
    assert lab.count(Project) == 1


def test_deleting_a_file_that_is_gone_is_harmless(lab):
    lab.on(lab.processed(), "DELETE", status=204)
    [path] = lab.env.stored_files()
    path.chmod(0o600)
    path.unlink()
    lab.work()
    [job] = lab.jobs("delete_document_file")
    assert job.status is JobStatus.COMPLETED


def test_a_document_file_goes_even_if_the_server_stops_at_once(lab):
    """Its deletion is recorded together with that of the document."""
    lab.on(lab.processed(), "DELETE", status=204)
    [job] = lab.jobs("delete_document_file")
    assert job.status is JobStatus.QUEUED
    lab.work()
    assert lab.env.stored_files() == []
