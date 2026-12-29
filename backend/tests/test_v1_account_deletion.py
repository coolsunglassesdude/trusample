"""Deleting an account with everything that belongs to nobody else."""

import logging
import time
import uuid
from types import SimpleNamespace

import databases
import pytest
from conftest import agree, read_here
from sqlalchemy import event, func, insert, select, update
from sqlalchemy.exc import OperationalError
from test_v1_accounts import (  # noqa: F401
    ANA,
    BEN,
    COOKIE,
    DEVICE,
    OLD_LINK,
    OTHER,
    PASSWORD,
    TOO_MANY,
    accounts,
    fast,
    make_accounts,
)
from test_v1_datasets import at_once
from test_v1_explanations import claude  # noqa: F401
from test_v1_project_deletion import Deleting

from app.accounts import deletion, limits, passwords, service
from app.accounts.errors import NotAvailableError
from app.database.connection import create_db_engine
from app.database.models import (
    Account,
    AccountAttempt,
    AccountEmail,
    AccountSession,
    Base,
    Project,
    ProjectMember,
    UsageEvent,
)
from app.database.repositories import ProjectRepository
from app.ingestion import isolation
from app.project_brain import projects as projects_service
from app.usage import UsageLimits

SIGNED_OUT = "You are not signed in any more."
CHANGED = "Your projects have changed, so nothing was deleted."


class Person(Deleting):
    """An account that is signed in, with a browser and an open project of its own."""

    def __init__(self, env):
        super().__init__(env)
        self.browser = env.client

    def account(self, status=200):
        return self.call("GET", "/auth/account", status)

    def leave(self, status=204, password=PASSWORD, own=1, shared=0, **options):
        body = {"password": password, "ownProjects": own, "sharedProjects": shared}
        return self.call("POST", "/auth/delete-account", status, json=body, **options)

    @property
    def id(self):
        with self.sessions() as session:
            return session.scalar(
                select(func.max(ProjectMember.user_id)).where(
                    ProjectMember.project_id == uuid.UUID(self.env.project_id)
                )
            )

    def share_with(self, other_id):
        """There is no screen for it yet."""
        with self.sessions() as session:
            session.add(
                ProjectMember(
                    project_id=uuid.UUID(self.env.project_id), user_id=other_id
                )
            )
            session.commit()


def project_body(name="New"):
    return {"name": name, "description": "", "category": "Biology", "status": "active"}


def person(accounts, email, project="Own"):  # noqa: F811
    accounts.account(email)
    browser = accounts.browser()
    accounts.sign_in(email, client=browser)
    created = browser.post("/api/v1/projects", json=project_body(project)).json()
    values = {"client": browser, "project_id": created["id"]}
    return Person(SimpleNamespace(**{**vars(accounts.env), **values}))


@pytest.fixture
def ben(accounts):  # noqa: F811
    """Someone else. What is theirs must never change."""
    ben = person(accounts, BEN)
    ben.upload("bens.txt")
    ben.work()
    return ben


@pytest.fixture
def lab(accounts, ben):  # noqa: F811
    ana = person(accounts, ANA)
    ana.user_id = ana.id
    return ana


def everything(env, *, without=()):
    """All rows of all tables, and all files."""
    with env.app.state.session_factory() as session:
        rows = {
            table.name: sorted(repr(row) for row in session.execute(select(table)))
            for table in Base.metadata.sorted_tables
            if table.name not in without
        }
    return rows, sorted(env.stored_files())


def stored_bytes(anyone, user_id=None):
    with anyone.sessions() as session:
        return UsageLimits(session, anyone.env.settings)._stored_bytes(user_id)


# These tables count or work for everyone. They hold no names or addresses.
COUNTING = ("jobs", "usage_events", "retired_numbers", "account_attempts")


# What is deleted, and what stays


def test_nothing_of_the_account_is_left(accounts, ben, lab, claude, caplog):  # noqa: F811
    # As if Ana had never been here.
    lab.leave()
    before = everything(accounts.env, without=COUNTING)
    ana = person(accounts, ANA)
    ana_id = ana.id
    _, findings, _ = ana.fill()
    agree(ana.browser)
    ana.explained(findings)
    assert ana.written("combined")["status"] == "ready"
    ana.open_project("Second")
    accounts.post("request-password-reset", email=ANA)
    accounts.work()
    assert everything(accounts.env, without=COUNTING) != before
    assert [f for f in accounts.env.stored_files() if f.suffix == ".rows"]
    assert stored_bytes(ana, ana_id) > 0
    assert ana.account() == {
        "name": "Ana", "email": ANA, "ownProjects": 2, "sharedProjects": 0,
    }  # fmt: skip

    with caplog.at_level(logging.DEBUG):
        ana.leave(own=2)
        accounts.work()
    assert everything(accounts.env, without=COUNTING) == before
    assert stored_bytes(ben, ana_id) == 0
    rows, _ = everything(accounts.env)
    for table, records in rows.items():
        assert ANA not in str(records), table
        if table not in ("jobs", "usage_events"):  # there it leads to nobody
            assert ana_id not in str(records), table
            assert uuid.UUID(ana_id).hex not in str(records), table
    assert f"Account deleted id={ana_id} projects=2 kept=0" in caplog.text
    assert ANA not in caplog.text
    assert PASSWORD not in caplog.text
    assert ben.list()[0]["filename"] == "bens.txt"


def test_an_account_deleted_while_a_dataset_is_prepared(lab, ben, monkeypatch):
    before = everything(lab.env, without=COUNTING)[1], stored_bytes(ben)
    lab.register()
    calls = []

    def read(stream, request, rows=None):
        found = read_here(stream, request, rows)
        if request["task"] == "table":
            calls.append(lab.leave())
        return found

    monkeypatch.setattr(isolation, "_run", read)
    lab.work()
    assert len(calls) == 1
    assert (sorted(lab.env.stored_files()), stored_bytes(ben)) == before


def test_shared_projects_stay_with_their_files(lab, ben, claude):  # noqa: F811
    run, findings, _ = lab.fill()
    lab.explained(findings)
    report = lab.written("combined")
    lab.share_with(ben.id)
    shared = lab.env.project_id
    bens = Person(SimpleNamespace(**{**vars(ben.env), "project_id": shared}))
    lab.open_project("Only Ana's")
    lab.upload("anas.txt")
    lab.work()

    def seen():
        documents = [bens.on(d) for d in bens.list()]
        originals = [
            bens.browser.get(
                f"/api/v1{bens.project}/documents/{d['id']}/original"
            ).content
            for d in documents
        ]
        pdf = bens.pdf(report["id"])
        assert pdf.status_code == 200
        results = bens.call("GET", f"{bens.project}/validation-runs/{run}/results")
        return documents, originals, pdf.content, results, bens.overview()

    def files():
        return {p for p in lab.env.stored_files() if shared in str(p)}

    before, files_before = seen(), files()
    assert len(files_before) == 5  # 3 originals, prepared rows and a PDF
    details = lab.account()
    assert (details["ownProjects"], details["sharedProjects"]) == (1, 1)
    lab.leave(own=1, shared=1)
    lab.work()
    assert seen() == before
    assert files() == files_before
    assert not [p for p in lab.env.stored_files() if lab.env.project_id in str(p)]
    assert sorted(p["name"] for p in bens.call("GET", "/projects")) == ["Own", "Own"]
    with lab.sessions() as session:
        members = select(ProjectMember.user_id).where(
            ProjectMember.project_id == uuid.UUID(shared)
        )
        assert session.scalars(members).all() == [ben.id]
    assert ben.account()["ownProjects"] == 2  # now only Ben can open it
    bens.upload("later.txt")  # and still work in it


def test_a_member_without_an_account_counts_as_someone_else(lab):
    lab.share_with("alice")
    lab.leave(shared=1, own=0)
    with lab.sessions() as session:
        assert session.get(Project, uuid.UUID(lab.env.project_id))


# Access ends


def test_all_browsers_are_signed_out(accounts, lab):  # noqa: F811
    other = accounts.browser()
    accounts.sign_in(ANA, client=other)
    kept = dict(lab.browser.cookies)
    assert set(kept) == {COOKIE, DEVICE}
    reset = accounts.reset_link(ANA)

    lab.leave()
    assert dict(lab.browser.cookies) == {}
    lab.call("GET", "/projects", 401)
    assert accounts.projects(other).status_code == 401
    cookie = "; ".join(f"{name}={value}" for name, value in kept.items())
    stolen = accounts.projects(accounts.browser(), headers={"Cookie": cookie})
    assert stolen.status_code == 401
    accounts.sign_in(ANA, status=401)
    error = accounts.post("reset-password", 422, token=reset, password=OTHER)
    assert error == OLD_LINK
    accounts.post("request-password-reset", email=ANA)
    sent = len(accounts.sent)
    accounts.work()
    assert len(accounts.sent) == sent


def test_signing_up_again_shows_nothing_old(accounts, lab):  # noqa: F811
    lab.upload()
    old_id, project = lab.id, lab.project
    lab.leave()
    accounts.work()
    accounts.account(ANA, OTHER)
    browser = accounts.browser()
    accounts.sign_in(ANA, OTHER, client=browser)
    assert accounts.projects(browser).json() == []
    assert browser.get(f"/api/v1{project}").status_code == 404
    assert browser.get("/api/v1/activity").json()["items"] == []
    with accounts.sessions() as session:
        new = session.scalar(select(Account.id).where(Account.email == ANA))
    assert str(new) != old_id


def test_an_email_that_waits_is_not_sent(accounts, lab):  # noqa: F811
    accounts.post("request-password-reset", email=ANA)
    sent = len(accounts.sent)
    lab.leave()
    accounts.work()
    assert len(accounts.sent) == sent
    assert accounts.count(AccountEmail) == 0


def test_usage_still_counts_for_everyone(accounts, lab):  # noqa: F811
    lab.upload()
    used = accounts.count(UsageEvent)
    lab.leave()
    assert accounts.count(UsageEvent) == used == 2  # Ben's and Ana's upload


# Refusals


def test_the_password_is_needed(accounts, lab):  # noqa: F811
    before = everything(accounts.env, without=["account_attempts"])
    for wrong in (OTHER, "", PASSWORD.upper()):
        error = lab.leave(422, password=wrong)
        assert error == {
            "code": "invalid",
            "message": "The password is not correct. Nothing was deleted.",
        }
    url = "/api/v1/auth/delete-account"
    for body in ({}, {"password": PASSWORD}, {"password": PASSWORD, "ownProjects": 1}):
        answer = lab.browser.post(url, json=body)
        assert answer.status_code == 422
        assert PASSWORD not in answer.text
    assert everything(accounts.env, without=["account_attempts"]) == before
    lab.account()  # still signed in
    lab.leave()


def test_guessing_the_password_is_limited(accounts, lab, ben):  # noqa: F811
    other = accounts.browser("9.9.9.9")
    accounts.sign_in(ANA, client=other)
    for _ in range(10):
        lab.leave(422, password=OTHER)
    error = lab.leave(429)
    assert error == {"code": "unavailable", "message": TOO_MANY.format(15)}
    lab.browser = lab.env.client = other  # it counts for the account, not the browser
    lab.leave(429)
    ben.leave()  # nobody else is held up
    accounts.sign_in(ANA)  # nor signing in
    accounts.change(
        AccountAttempt, created_at=limits.Window(minutes=16).start
    )
    lab.leave()


def test_attempts_do_not_count_while_the_server_is_busy(accounts, lab, monkeypatch):  # noqa: F811
    def busy(*_):
        raise NotAvailableError("busy", "Busy.")

    with monkeypatch.context() as patch:
        patch.setattr(deletion, "is_password", busy)
        for _ in range(12):
            lab.leave(503)
    lab.leave()


@pytest.mark.parametrize("own, shared", [(0, 0), (2, 0), (0, 1), (1, 1)])
def test_only_what_was_shown_is_deleted(accounts, lab, own, shared):  # noqa: F811
    before = everything(accounts.env, without=["account_attempts"])
    error = lab.leave(409, own=own, shared=shared)
    assert error["code"] == "invalid"
    assert error["message"].startswith(CHANGED)
    assert everything(accounts.env, without=["account_attempts"]) == before


def test_other_websites_cannot_delete_an_account(lab):
    lab.leave(403, headers={"Origin": "https://evil.example.com"})
    lab.leave(headers={"Origin": "http://localhost:3000"})


@pytest.mark.parametrize("mode", ["dev_header", "disabled"])
def test_there_are_no_accounts_in_other_modes(make_env, mode):
    client = make_env(auth_mode=mode).client
    assert client.get("/api/v1/auth/account").status_code == 503
    assert client.post("/api/v1/auth/delete-account", json={}).status_code == 503


# Failures: everything or nothing


def test_a_failure_at_any_step_leaves_everything(accounts, ben, lab, claude, monkeypatch):  # noqa: F811
    lab.fill()
    lab.written("validation")
    lab.share_with(ben.id)
    lab.open_project("Only Ana's")
    lab.upload()
    lab.work()
    monkeypatch.setattr(limits, "deletion_limits", lambda _: [limits.Limit("x", 999)])
    before = everything(accounts.env, without=["account_attempts"])
    state = SimpleNamespace(step=0, stop_at=0)

    def interrupt(_connection, _cursor, statement, *_rest):
        if state.step or statement.startswith("UPDATE accounts"):
            state.step += 1
        if state.step and state.step == state.stop_at:
            raise RuntimeError("stopped")

    def interrupt_commit(_connection):
        if state.step and state.stop_at == -1:
            raise RuntimeError("stopped")

    engine = accounts.env.app.state.engine
    event.listen(engine, "before_cursor_execute", interrupt)
    event.listen(engine, "commit", interrupt_commit)
    try:
        for stop_at in [-1, *range(1, 200)]:
            state.step, state.stop_at = 0, stop_at
            body = {"password": PASSWORD, "ownProjects": 1, "sharedProjects": 1}
            answer = lab.browser.post("/api/v1/auth/delete-account", json=body)
            if answer.status_code == 204:
                break
            assert answer.status_code == 500
            state.step, state.stop_at = 0, 0
            assert everything(accounts.env, without=["account_attempts"]) == before
            lab.account()
    finally:
        event.remove(engine, "before_cursor_execute", interrupt)
        event.remove(engine, "commit", interrupt_commit)
    assert 40 < stop_at < 199  # it was stopped at every single one
    accounts.work()
    assert accounts.count(Account) == 1


def test_a_busy_database_deletes_nothing(make_accounts, tmp_path):  # noqa: F811
    url = databases.impatient(databases.new_url(tmp_path))
    accounts = make_accounts(  # noqa: F811
        database_url=url.render_as_string(hide_password=False)
    )
    lab = person(accounts, ANA)
    # SQLite can't even count the attempt, because all of it is locked.
    counted = ("account_attempts",) if databases.IS_POSTGRESQL else ()
    before = everything(accounts.env, without=counted)
    other = accounts.env.app.state.engine.connect()
    other.execute(update(Account).values(name=Account.name))
    error = lab.leave(503)
    assert error == {
        "code": "unavailable",
        "message": "TruSample is busy, so nothing was deleted. Try again.",
    }
    other.close()
    assert everything(accounts.env, without=counted) == before
    lab.leave()


# At the same time


def answers(*actions):
    """Run them at once. Return the status codes in the same order."""
    waiting, found = list(enumerate(actions)), {}

    def run():
        n, action = waiting.pop()
        found[n] = action().status_code

    at_once(len(actions), run)
    return [found[n] for n in range(len(actions))]


def leaving(someone, own=1, shared=0):
    body = {"password": PASSWORD, "ownProjects": own, "sharedProjects": shared}
    return lambda: someone.browser.post("/api/v1/auth/delete-account", json=body)


def test_nothing_changes_between_looking_and_deleting(accounts, lab, monkeypatch):  # noqa: F811
    """The account is locked before anything is read that decides something.

    On SQLite, that locks the whole database.
    """
    url = databases.impatient(accounts.env.settings.database_url)
    real, probed = deletion.AccountDeletionService._delete_records, []

    def probe(self, *args):
        other = create_db_engine(url)
        busy = pytest.raises(OperationalError, match="locked|lock timeout")
        with other.connect() as connection, busy:
            connection.execute(update(Account).values(name=Account.name))
        other.dispose()
        probed.append(True)
        real(self, *args)

    monkeypatch.setattr(deletion.AccountDeletionService, "_delete_records", probe)
    lab.leave()
    assert probed


def test_the_last_member_is_asked_again(accounts, monkeypatch):  # noqa: F811
    """Both see that the project has another member, and leave at the same time."""
    real = deletion.AccountDeletionService._projects_of

    def slow(self, user_id):
        found = real(self, user_id)
        time.sleep(0.05)  # so that they would overlap if nothing kept them apart
        return found

    monkeypatch.setattr(deletion.AccountDeletionService, "_projects_of", slow)
    for _ in range(5):
        accounts.change(AccountAttempt, created_at=limits.Window(61).start)
        ana, ben = person(accounts, ANA), person(accounts, BEN)
        ben.delete()
        ana.share_with(str(ben_id := _account_id(accounts, BEN)))
        assert ben_id
        project = uuid.UUID(ana.env.project_id)
        got = answers(leaving(ana, 0, 1), leaving(ben, 0, 1))
        assert sorted(got) == [204, 409]
        stays = ana if got[0] == 409 else ben
        with accounts.sessions() as session:
            assert session.get(Project, project)
            of = select(func.count()).where(ProjectMember.project_id == project)
            assert session.scalar(of) == 1
        assert stays.account()["ownProjects"] == 1
        assert leaving(stays)().status_code == 204
        with accounts.sessions() as session:
            assert session.get(Project, project) is None


def _account_id(accounts, email):  # noqa: F811
    with accounts.sessions() as session:
        return session.scalar(select(Account.id).where(Account.email == email))


def test_deleting_the_same_account_several_times_at_once(accounts, lab):  # noqa: F811
    lab.upload()
    got = answers(*[leaving(lab)] * 4)
    assert sorted(got) == [204, 401, 401, 401]
    assert accounts.count(Account) == 1
    kinds = [kind for kind, _ in lab.jobs()]
    assert kinds.count("delete_project_files") == 1


def test_creating_projects_at_the_same_time_leaves_none_without_owner(accounts):  # noqa: F811
    for _ in range(8):
        accounts.change(AccountAttempt, created_at=limits.Window(61).start)
        ana = person(accounts, ANA)
        body = project_body()
        got = answers(
            leaving(ana), lambda: ana.browser.post("/api/v1/projects", json=body)
        )
        assert got in ([204, 401], [409, 201]), got
        if got[0] == 409:
            ana.leave(own=2)
        with accounts.sessions() as session:
            users = select(ProjectMember.user_id)
            assert session.scalars(users).all() == ["alice"]
            assert session.scalar(select(func.count()).select_from(Project)) == 1


def test_a_project_is_not_created_for_an_account_that_is_gone(accounts, lab, monkeypatch):  # noqa: F811
    """The request was let in just before the account was deleted."""
    real = projects_service.lock_account

    def late(session, account_id):
        assert leaving(lab)().status_code == 204
        return real(session, account_id)

    body = project_body()
    projects = accounts.count(Project)
    monkeypatch.setattr(projects_service, "lock_account", late)
    lab.call("POST", "/projects", 401, json=body)
    assert accounts.count(Project) == projects - 1


@pytest.mark.parametrize(
    "work", ["upload", "experiment", "run", "report", "explain", "dataset", "delete"]
)
def test_requests_that_were_already_let_in(accounts, ben, lab, claude, monkeypatch, work):  # noqa: F811
    run, findings, ref = lab.fill()
    real, gone = ProjectRepository.is_member, []

    def let_in(self, project_id, user_id):
        result = real(self, project_id, user_id)
        if not gone:
            gone.append(True)
            assert leaving(lab)().status_code == 204
        return result

    explain = f"{lab.project}/validation-runs/{run}/explanations"
    files = {"file": ("late.txt", b"Late notes")}
    calls = {
        "upload": lambda: lab.browser.post(
            f"/api/v1{lab.project}/documents",
            files=files, data={"category": "methodology"},
        ),
        "experiment": lambda: lab.browser.post(
            f"/api/v1{lab.project}/experiments", json={"name": "N", "description": ""}
        ),
        "run": lambda: lab.start(ref, status=None),
        "report": lambda: lab.browser.post(
            f"/api/v1{lab.project}/validation-runs/{run}/reports",
            json={"type": "validation"},
        ),
        "explain": lambda: lab.browser.post(
            f"/api/v1{explain}", json={"findingIds": findings}
        ),
        "dataset": lambda: lab.browser.get(f"/api/v1{lab.project}/datasets"),
        "delete": lambda: lab.browser.delete(f"/api/v1{lab.project}"),
    }  # fmt: skip
    if work == "run":
        calls["run"] = lambda: started(lab, ref)
    monkeypatch.setattr(ProjectRepository, "is_member", let_in)
    status = calls[work]().status_code
    assert gone
    # Adding an experiment gives a general error whenever its project is just deleted.
    assert status != 500 or work == "experiment"
    asked = len(claude.sent)
    accounts.work()
    assert len(claude.sent) == asked  # nothing more was sent to Claude
    left = {f.parent.name for f in accounts.env.stored_files()}
    assert left == {str(ben.env.project_id)}
    with accounts.sessions() as session:
        names = session.scalars(select(Project.name)).all()
        assert sorted(names) == ["Own", "Plants"]
        for table in ("documents", "dataset_runs", "reports", "experiments"):
            table = Base.metadata.tables[table]
            projects = set(session.scalars(select(table.c.project_id)))
            assert projects <= {uuid.UUID(ben.env.project_id)}, table.name


def started(lab, ref):
    lab.start(ref, status=404)
    return SimpleNamespace(status_code=404)


def test_signing_in_while_the_account_is_deleted(accounts, lab, monkeypatch):  # noqa: F811
    real = passwords.is_password

    def late(password, stored):
        result = real(password, stored)
        assert leaving(lab)().status_code == 204
        return result

    monkeypatch.setattr(service, "is_password", late)
    accounts.sign_in(ANA, status=401)
    with accounts.sessions() as session:
        owners = set(session.scalars(select(AccountSession.account_id)))
        assert owners <= set(session.scalars(select(Account.id)))
    assert COOKIE not in accounts.client.cookies


def test_choosing_a_password_while_the_account_is_deleted(accounts, lab, monkeypatch):  # noqa: F811
    reset, real = accounts.reset_link(ANA), service.hash_password

    def late(password):
        assert leaving(lab)().status_code == 204
        return real(password)

    monkeypatch.setattr(service, "hash_password", late)
    error = accounts.post("reset-password", 422, token=reset, password=OTHER)
    assert error == OLD_LINK
    assert accounts.count(Account) == 1


def test_a_password_that_changes_meanwhile_stops_it(accounts, lab, monkeypatch):  # noqa: F811
    """Whoever changed it may have done so because someone else used the account."""
    reset, real = accounts.reset_link(ANA), deletion.is_password

    def late(password, stored):
        accounts.post("reset-password", token=reset, password=OTHER)
        return real(password, stored)

    monkeypatch.setattr(deletion, "is_password", late)
    error = lab.leave(401)
    assert error["message"] == SIGNED_OUT
    assert accounts.count(Account) == 2
    accounts.sign_in(ANA, OTHER)
    assert len(accounts.projects().json()) == 1


def test_large_numbers_of_projects(accounts, lab):  # noqa: F811
    with accounts.sessions() as session:
        ids = [uuid.uuid4() for _ in range(300)]
        session.execute(insert(Project), [{"id": i, "name": "P"} for i in ids])
        session.execute(
            insert(ProjectMember),
            [{"project_id": i, "user_id": lab.user_id} for i in ids],
        )
        session.commit()
    lab.leave(own=301)
    assert accounts.count(Project) == 2
