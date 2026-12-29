"""Deleting a project with everything in it. Claude is simulated."""

import uuid

import pytest
from sqlalchemy import DateTime, Enum, Float, Integer, Uuid, func, insert, select
from test_v1_documents import BOB
from test_v1_explanations import NOTES, claude, states  # noqa: F401
from test_v1_reports import Reporting

from app.checks import service as checks_service
from app.database.models import Base, Job, JobStatus, Project, RetiredNumber, utc_now
from app.explanation import findings as explanation_service
from app.project_brain import deletion
from app.reports import service as reports_service

# The only tables that may keep something after every project is gone.
SHARED = {
    "accounts", "account_attempts", "account_devices", "account_emails",
    "account_sessions", "ai_consents", "jobs", "retired_numbers", "usage_events",
    "usage_lock",
}  # fmt: skip


class Deleting(Reporting):
    def delete(self, status=204, **options):
        return self.call("DELETE", self.project, status, **options)

    def open_project(self, name="Next"):
        """Go on in a new project, with an experiment."""
        body = {
            "name": name, "description": "", "category": "Biology", "status": "active",
        }  # fmt: skip
        self.env.project_id = self.call("POST", "/projects", 201, json=body)["id"]
        self.__init__(self.env)

    def fill(self):
        """One of everything that the website can make."""
        self.plan()
        self.context("review.txt", NOTES)
        ref = self.ready()
        self.prepare(ref)
        run = self.finished(ref)
        findings = [finding["id"] for finding in run["findings"]]
        self.review(findings[0], "action_required")
        return run["run"]["id"], findings, ref

    def jobs(self):
        with self.sessions() as session:
            return [(j.kind, j.status) for j in session.scalars(select(Job))]


@pytest.fixture
def lab(env):
    return Deleting(env)


@pytest.fixture
def no_waiting(monkeypatch):
    monkeypatch.setattr(deletion, "_FILE_WAITS", (0, 0))


# Records


def add_one_of_everything(session, number):
    """A row in every table, all of one project. Later tables are included by themselves."""
    keys = {}  # table: its row
    for table in Base.metadata.sorted_tables:
        if table.name in SHARED:
            continue
        row = {}
        for column in table.columns:
            [*foreign] = column.foreign_keys
            if foreign and foreign[0].column.table is not table:
                target = foreign[0].column
                row[column.name] = keys[target.table.name][target.name]
            elif foreign:
                row[column.name] = None
            elif isinstance(column.type, Uuid):
                row[column.name] = uuid.uuid4()
            elif column.nullable or column.server_default is not None:
                continue
            elif isinstance(column.type, Enum):
                row[column.name] = next(iter(column.type.enum_class))
            elif isinstance(column.type, DateTime):
                row[column.name] = utc_now()
            elif isinstance(column.type, Integer | Float):
                row[column.name] = number
            elif column.type.python_type is dict:
                row[column.name] = {}
            else:
                row[column.name] = f"text {number}"
        if table.name == "research_items":  # either a file or a text
            row["file_version"] = 1
        session.execute(insert(table).values(row))
        keys[table.name] = row
    return keys["projects"]["id"]


def test_no_table_keeps_anything_and_other_projects_stay(env):
    sessions = env.app.state.session_factory
    with sessions() as session:
        session.execute(Base.metadata.tables["project_members"].delete())
        session.execute(Base.metadata.tables["projects"].delete())
        doomed, kept = (add_one_of_everything(session, number) for number in (1, 2))
        session.commit()
    with sessions() as session:
        deletion.ProjectDeletionService(session, env.app.state.jobs).delete(doomed)
    with sessions() as session:
        counts = {
            table.name: session.scalar(select(func.count()).select_from(table))
            for table in Base.metadata.sorted_tables
            if table.name not in SHARED
        }
        assert counts == dict.fromkeys(counts, 1)
        assert session.scalars(select(Project.id)).all() == [kept]


def test_everything_disappears_from_the_website_and_the_disk(lab, claude):  # noqa: F811
    keep = lab.env.project_id
    lab.upload("mine.txt")
    lab.work()
    kept_files = set(lab.env.stored_files())
    kept_activity = lab.call("GET", "/activity")

    lab.open_project("Gone")
    run, findings, _ = lab.fill()
    assert set(states(lab.explained(findings))) == {"completed"}
    report = lab.written("combined", run=run)
    assert report["status"] == "ready"
    assert len(lab.env.stored_files()) == len(kept_files) + 5
    # 3 originals, the prepared rows of one, and a PDF.

    lab.delete()
    assert lab.call("GET", lab.project, 404) == {
        "code": "not_found", "message": "This project does not exist.",
    }  # fmt: skip
    lab.delete(404)
    lab.report(report["id"], 404)
    assert [p["id"] for p in lab.call("GET", "/projects")] == [str(keep)]
    assert lab.call("GET", "/activity") == kept_activity
    assert lab.call("GET", "/dashboard")["statistics"] == {
        "projects": 1, "datasets": 0, "validationRuns": 0, "issuesRequiringReview": 0,
    }  # fmt: skip

    lab.work()
    assert set(lab.env.stored_files()) == kept_files
    assert not (lab.env.settings.storage_dir / lab.env.project_id).exists()


def test_someone_else_cannot_delete_a_project(lab):
    error = lab.delete(404, headers=BOB)
    assert error == {"code": "not_found", "message": "This project does not exist."}
    assert lab.call("GET", lab.project)["name"] == "Plants"
    assert lab.jobs() == []


def test_nothing_is_deleted_if_something_goes_wrong(lab, monkeypatch):
    lab.upload()

    def fail(*_):
        raise RuntimeError

    monkeypatch.setattr(lab.env.app.state.jobs, "add", fail)
    with lab.sessions() as session, pytest.raises(RuntimeError):
        service = deletion.ProjectDeletionService(session, lab.env.app.state.jobs)
        service.delete(lab.env.project_id)
    assert len(lab.list()) == 1
    assert len(lab.env.stored_files()) == 1


@pytest.mark.parametrize("clashes, status", [(1, 204), (3, 409)])
def test_a_record_added_meanwhile(lab, monkeypatch, clashes, status):
    lab.upload()
    real, tries = deletion._owned_rows, []

    def overlook(project_id):
        """Miss every record at first, as if they were all added just now."""
        tries.append(project_id)
        rows = real(project_id)
        table = Project.__table__
        return {table: rows[table]} if len(tries) <= clashes else rows

    monkeypatch.setattr(deletion, "_owned_rows", overlook)
    error = lab.delete(status)
    if status == 409:
        assert "Try again" in error["message"]
        assert len(lab.list()) == 1  # nothing was deleted
    else:
        lab.call("GET", lab.project, 404)


# Numbers


def test_numbers_of_deleted_runs_and_reports_are_not_used_again(lab):
    run, *_ = lab.fill()
    report = lab.written(run=run)
    assert (run, report["id"]) == ("VR-0001", "RP-0001")
    lab.delete()

    for number in (2, 3):  # also when the remembered number has to change
        lab.open_project(f"Project {number}")
        run, *_ = lab.fill()
        assert run == f"VR-000{number}"
        assert lab.written(run=run)["id"] == f"RP-000{number}"
        lab.delete()

    # Deleting an older project later doesn't bring numbers back.
    lab.open_project("Older")
    older = Deleting.__new__(Deleting)
    older.__dict__ = dict(lab.__dict__)
    lab.fill()  # VR-0004
    lab.open_project("Newer")
    lab.fill()  # VR-0005
    lab.delete()
    older.delete()
    with lab.sessions() as session:
        found = {
            r.table_name: r.highest for r in session.scalars(select(RetiredNumber))
        }
    assert found == {"dataset_runs": 5, "reports": 3}


# Files


def test_a_file_in_use_is_deleted_a_little_later(lab, monkeypatch):
    lab.upload()
    lab.work()
    [path] = lab.env.stored_files()
    storage, tries = lab.env.app.state.storage, []
    real = storage.discard_folder

    def busy_once(folder):
        tries.append(folder)
        if len(tries) == 1:
            raise PermissionError
        real(folder)

    monkeypatch.setattr(storage, "discard_folder", busy_once)
    monkeypatch.setattr(deletion.time, "sleep", lambda seconds: None)
    lab.delete()
    lab.work()
    assert len(tries) == 2
    assert not path.exists()


def test_files_that_cannot_be_deleted_are_reported(
    lab, monkeypatch, no_waiting, caplog
):
    lab.upload()
    lab.work()

    def busy(folder):
        raise PermissionError

    monkeypatch.setattr(lab.env.app.state.storage, "discard_folder", busy)
    lab.delete()
    lab.work()
    assert lab.jobs()[-1] == ("delete_project_files", JobStatus.FAILED)
    assert f"Files not deleted project={lab.env.project_id}" in caplog.text


def test_storage_deletes_one_folder_and_can_repeat_it(env):
    storage = env.app.state.storage
    env.upload(("a.csv", b"a,b\n1,2\n"))
    [mine] = env.stored_files()
    other = env.settings.storage_dir / "other" / "b.csv"
    other.parent.mkdir()
    other.write_bytes(b"x")
    storage.discard_folder(mine.parent.name)
    storage.discard_folder(mine.parent.name)
    assert env.stored_files() == [other]
    for folder in ("", ".", "..", "../elsewhere"):
        with pytest.raises(ValueError, match="storage directory"):
            storage.discard_folder(folder)
    assert env.stored_files() == [other]


# Work that is still going on


@pytest.mark.parametrize("started", [False, True])
@pytest.mark.parametrize(
    "work, module, step",
    [
        ("document", None, None),
        ("dataset", None, None),
        ("run", checks_service, "_run_check"),
        ("report", reports_service, "render_pdf"),
    ],
)
def test_work_in_progress_leaves_nothing_behind(
    lab, monkeypatch, no_waiting, work, module, step, started
):
    storage = lab.env.app.state.storage
    if work in ("run", "report"):
        run, _, ref = lab.fill()
    if work == "document":
        lab.upload()
    elif work == "dataset":
        lab.register()
    elif work == "run":
        lab.start(ref)
    else:
        lab.generate_report(run=run)

    if started:  # delete it in the middle of the job
        target, name = (module, step) if module else (storage, "open")
        real, done = getattr(target, name), []

        def interrupted(*args, **options):
            result = real(*args, **options)
            if not done:
                done.append(True)
                lab.delete()
            return result

        monkeypatch.setattr(target, name, interrupted)
        lab.work()
        assert done
    else:
        lab.delete()
        lab.work()
    lab.call("GET", lab.project, 404)
    assert lab.env.stored_files() == []
    with lab.sessions() as session:
        for table in Base.metadata.sorted_tables:
            if table.name not in SHARED:
                assert not session.execute(select(table)).first(), table.name


def test_nothing_more_is_sent_to_claude(lab, claude, monkeypatch):  # noqa: F811
    monkeypatch.setattr(explanation_service, "FINDINGS_PER_REQUEST", 1)
    run, findings, _ = lab.fill()
    assert len(findings) > 1
    asked = []
    real = explanation_service.FindingExplanationService._ask

    def ask(self, *args):
        asked.append(True)
        lab.delete()
        return real(self, *args)

    monkeypatch.setattr(explanation_service.FindingExplanationService, "_ask", ask)
    assert run == "VR-0001"
    lab.generate(findings)
    lab.work()
    assert asked == [True]
