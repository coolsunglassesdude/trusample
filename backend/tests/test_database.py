"""PostgreSQL in production: addresses, limits, and what happens when it is busy."""

import sys
import threading
import time
import uuid
from collections import Counter
from pathlib import Path

import databases
import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from pydantic import ValidationError
from sqlalchemy import func, select, text, update
from sqlalchemy.exc import OperationalError
from test_v1_datasets import at_once
from test_v1_project_deletion import Deleting
from test_v1_validation import TRIAL

from app import assign_projects, create_dev_project, rebuild_passages
from app.api.v1 import files
from app.config import Settings
from app.database import connection
from app.database.dataset_repositories import NamedDatasetRepository
from app.database.models import Base, Project
from app.jobs.queue import JobKind
from app.jobs.worker import JobWorker
from app.main import create_app
from app.project_brain.deletion import ProjectDeletionService

ADDRESS = "postgresql://app:SECRET@db.example.org/trusample"
BUSY = {"code": "unavailable", "message": "TruSample is busy right now. Try again."}

only_postgresql = pytest.mark.skipif(
    not databases.IS_POSTGRESQL, reason="SQLite lets only one transaction write"
)


@pytest.fixture
def configure(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)  # away from the developer's own .env

    def set_all(**values):
        for name, value in values.items():
            monkeypatch.setenv(f"TRUSAMPLE_{name}", value)

    return set_all


@pytest.fixture
def lab(make_env):
    return Deleting(
        make_env(max_uploads_per_hour=1000, max_runs_and_reports_per_hour=1000)
    )


# Addresses


def run_command(module, *arguments):
    """As ``python -m`` does."""

    def run():
        with pytest.MonkeyPatch.context() as patch:
            patch.setattr(sys, "argv", [module.__name__, *arguments])
            module.main()

    return run


def upgrade():
    command.upgrade(Config(str(Path(__file__).parents[1] / "alembic.ini")), "head")


@pytest.mark.parametrize("address", [{}, {"DATABASE_URL": "sqlite:///./SECRET.db"}])
@pytest.mark.parametrize(
    "start",
    [
        create_app,
        upgrade,
        run_command(assign_projects, "alice", "a@example.org"),
        run_command(create_dev_project, "Plants", "alice"),
        run_command(rebuild_passages),
    ],
    ids=["server", "migrations", "assign", "create", "rebuild"],
)
def test_production_never_uses_sqlite(configure, tmp_path, start, address):
    configure(**address)
    with pytest.raises(ValueError, match="must be the address of a PostgreSQL") as error:
        start()
    assert "SECRET" not in str(error.value)
    assert not list(tmp_path.iterdir())  # not even an empty file


def test_development_still_uses_sqlite(configure, tmp_path):
    configure(ENVIRONMENT="development")
    app = create_app()
    assert app.state.engine.dialect.name == "sqlite"
    with app.state.engine.connect():
        assert (tmp_path / "var" / "trusample.db").exists()
    app.state.engine.dispose()


@pytest.mark.parametrize("start", ["postgres", "postgresql", "postgresql+psycopg"])
def test_every_usual_address_of_postgresql_works(configure, start):
    configure(DATABASE_URL=ADDRESS.replace("postgresql", start))
    engine = create_app().state.engine  # connects when it is needed
    assert (engine.dialect.name, engine.driver) == ("postgresql", "psycopg")
    url = engine.url
    assert (url.password, url.host, url.database) == (
        "SECRET", "db.example.org", "trusample",
    )  # fmt: skip


# Limits


def test_the_number_of_connections_can_be_chosen(configure):
    configure(DATABASE_URL=ADDRESS)
    for value, total in ((None, 15), ("5", 5), ("30", 30)):
        if value:
            configure(DATABASE_CONNECTIONS=value)
        pool = connection.open_database(Settings(_env_file=None)).pool
        assert pool.size() + pool._max_overflow == total
        assert pool._timeout == 10
    configure(DATABASE_CONNECTIONS="4")
    with pytest.raises(ValidationError):
        Settings(_env_file=None)


def test_the_address_can_choose_other_limits():
    assert set(connection._limits({})) == {"connect_timeout", "options"}
    chosen = {"connect_timeout": "3", "options": "-c lock_timeout=1s"}
    assert connection._limits(chosen) == {}


@only_postgresql
def test_connections_have_the_limits_and_read_times_in_utc(env):
    with env.app.state.engine.connect() as database:
        assert database.scalar(text("SHOW lock_timeout")) == "15s"
        assert database.scalar(text("SHOW timezone")) == "UTC"


def test_a_download_keeps_no_connection(lab, monkeypatch):
    lab.plan()
    document = lab.context("notes.txt", b"Water the plants daily.")
    ref = lab.ready()
    run = lab.finished(ref)["run"]["id"]
    body = {"type": "validation"}
    url = f"{lab.project}/validation-runs/{run}/reports"
    report = lab.call("POST", url, 202, json=body)
    lab.work()
    pool, used, real = lab.env.app.state.engine.pool, [], files._chunks

    def watched(stream):
        for chunk in real(stream):
            used.append(pool.checkedout())
            yield chunk

    monkeypatch.setattr(files, "_chunks", watched)
    for path in (
        f"documents/{document['id']}/original",
        f"datasets/{ref['datasetId']}/versions/{ref['version']}/original",
        f"reports/{report['id']}/pdf",
    ):
        answer = lab.env.client.get(f"/api/v1{lab.project}/{path}")
        assert answer.status_code == 200 and answer.content, path
    assert used == [0, 0, 0]


# Busy


def test_waiting_too_long_for_a_connection_gives_a_clear_answer(env):
    engine = env.app.state.engine
    engine.pool._timeout = 0.1
    held = [engine.connect() for _ in range(15)]
    answer = env.client.get("/api/v1/projects")
    assert (answer.status_code, answer.json()) == (503, BUSY)
    answer = env.client.get("/api/projects")
    assert (answer.status_code, answer.json()["detail"]["code"]) == (503, "busy")
    for one in held:
        one.close()
    assert env.client.get("/api/v1/projects").status_code == 200


class Refusal(Exception):
    def __init__(self, sqlstate):
        self.sqlstate = sqlstate


def failing(monkeypatch, sqlstate, times):
    """Let deleting a project fail as if the database had refused it."""
    real, calls = ProjectDeletionService.delete_records, []

    def refuse(self, project_id):
        real(self, project_id)
        calls.append(project_id)
        if len(calls) <= times:
            raise OperationalError("DELETE", {}, Refusal(sqlstate))

    monkeypatch.setattr(ProjectDeletionService, "delete_records", refuse)
    return calls


def test_deleting_a_project_is_tried_again_after_a_deadlock(lab, monkeypatch):
    calls = failing(monkeypatch, "40P01", times=5)
    lab.delete()
    assert len(calls) == 6
    assert not lab.jobs()[1:]  # what was undone added no job


@pytest.mark.parametrize("sqlstate, tries", [("40P01", 6), ("55P03", 1)])
def test_if_it_stays_busy_nothing_is_deleted(lab, monkeypatch, sqlstate, tries):
    calls = failing(monkeypatch, sqlstate, times=99)
    assert lab.delete(503) == BUSY
    assert len(calls) == tries
    monkeypatch.undo()
    assert not lab.jobs()
    lab.delete()


def test_other_database_errors_stay_unexpected(lab, monkeypatch, caplog):
    calls = failing(monkeypatch, "08006", times=99)  # the connection was lost
    assert lab.delete(500)["code"] == "unknown"
    assert len(calls) == 1
    assert "Request failed error=OperationalError" in caplog.text


# At the same time, on a real PostgreSQL


def left(lab, project):
    project_id = uuid.UUID(project.rsplit("/", 1)[1])
    with lab.sessions() as session:
        counts = {
            table.name: session.scalar(
                select(func.count())
                .select_from(table)
                .where(table.c.project_id == project_id)
            )
            for table in Base.metadata.sorted_tables
            if "project_id" in table.c
        }
    return {name: count for name, count in counts.items() if count}


def add_version(lab, project, ref):
    return lab.env.client.post(
        f"/api/v1{project}/datasets/{ref['datasetId']}/versions",
        files={"file": ("a.csv", TRIAL)},
    )


@only_postgresql
def test_an_upload_and_the_deletion_of_its_project_clash(lab, monkeypatch):
    """Each waits for the other, so PostgreSQL undoes one of them."""
    lab.plan()
    ref, project = lab.ready(), lab.project
    real, inside, deadlocks = NamedDatasetRepository.latest_version, threading.Event(), []

    def slow(self, dataset_id):
        inside.set()
        time.sleep(0.7)  # meanwhile, the deletion starts to wait for this upload
        return real(self, dataset_id)

    def is_deadlock(error):
        deadlocks.append(error.orig.sqlstate)
        return deadlocks[-1] == "40P01"

    monkeypatch.setattr(NamedDatasetRepository, "latest_version", slow)
    monkeypatch.setattr("app.project_brain.deletion.is_deadlock", is_deadlock)
    monkeypatch.setattr("app.database.repositories.is_deadlock", is_deadlock)
    uploads = []
    upload = threading.Thread(
        target=lambda: uploads.append(add_version(lab, project, ref).status_code)
    )
    upload.start()
    assert inside.wait(10)
    lab.delete()
    upload.join()
    assert deadlocks == ["40P01"]
    assert uploads[0] in (201, 503)  # 503 if there was no project any more
    lab.work()
    assert left(lab, project) == {}
    assert lab.env.stored_files() == []


@only_postgresql
def test_waiting_too_long_for_a_record_gives_a_clear_answer(make_env, tmp_path):
    url = databases.impatient(databases.new_url(tmp_path))
    env = make_env(database_url=url.render_as_string(hide_password=False))
    path = f"/api/v1/projects/{env.project_id}"
    with env.app.state.engine.connect() as other:
        other.execute(update(Project).values(name=Project.name))
        answer = env.client.delete(path)
        assert (answer.status_code, answer.json()) == (503, BUSY)
    assert env.client.delete(path).status_code == 204


@only_postgresql
def test_uploads_runs_and_deletions_at_once(lab):
    for number in range(6):
        lab.open_project(f"P{number}")
        lab.plan()
        ref, project = lab.ready(), lab.project
        body = {
            "datasetId": ref["datasetId"], "version": ref["version"],
            "methodologyId": None, "type": "general", "checks": ["missing_data"],
        }  # fmt: skip
        runs = f"/api/v1{project}/validation-runs"
        actions = [
            lambda: ("upload", add_version(lab, project, ref).status_code),
            lambda: ("upload", add_version(lab, project, ref).status_code),
            lambda: ("run", lab.env.client.post(runs, json=body).status_code),
            lambda: ("delete", lab.env.client.delete(f"/api/v1{project}").status_code),
        ]
        waiting = iter(actions)
        lock = threading.Lock()

        def next_one():
            with lock:
                action = next(waiting)
            return action()

        found = at_once(len(actions), next_one)
        assert ("delete", 204) in found
        uploads = {status for action, status in found if action == "upload"}
        assert uploads <= {201, 404, 503}, found
        lab.work()
        assert left(lab, project) == {}


@only_postgresql
def test_with_several_servers_each_job_runs_once(env):
    done, lock = Counter(), threading.Lock()

    def run(session, payload):
        with lock:
            done[payload["n"]] += 1

    jobs, sessions = env.app.state.jobs, env.app.state.session_factory
    jobs.register("sample", JobKind(run, lambda *_: None))
    with sessions() as session:
        for number in range(100):
            jobs.add(session, "sample", {"n": number}, user_id=f"user{number % 10}")
        session.commit()
    servers = [JobWorker(sessions, jobs, threads=2, poll_seconds=0.05) for _ in range(4)]
    with TestClient(env.app):
        for server in servers:
            server.start()
        end = time.monotonic() + 60
        while len(done) < 100 and time.monotonic() < end:
            time.sleep(0.05)
        for server in servers:
            server.stop()
    assert len(done) == 100 and set(done.values()) == {1}
