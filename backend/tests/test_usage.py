"""What each person, and everyone together, may use. See app/usage.py."""

import logging
import time
from datetime import timedelta

import httpx2 as httpx
import pytest
from conftest import agree
from sqlalchemy import func, select
from test_v1_datasets import at_once
from test_v1_documents import BOB
from test_v1_explanations import claude, many, states  # noqa: F401
from test_v1_project_deletion import Deleting

from app.config import MB, Settings
from app.database.models import (
    Dataset,
    DatasetRun,
    Document,
    DocumentStatus,
    ExplanationRequest,
    Job,
    Project,
    ProjectFile,
    ProjectMember,
    Report,
    UsageEvent,
    UsageKind,
    utc_now,
)
from app.ingestion.storage import LocalOriginalStorage
from app.usage import LimitError, UsageLimits, _size

PROJECT = {"name": "Next", "description": "", "category": "Other", "status": "active"}


class Limited(Deleting):
    def used(self, kind=None):
        """The amount of every event, the oldest first."""
        query = select(UsageEvent.amount).order_by(UsageEvent.created_at)
        with self.sessions() as session:
            return session.scalars(
                query if kind is None else query.where(UsageEvent.kind == kind)
            ).all()

    def pass_time(self, **time):
        with self.sessions() as session:
            for event in session.scalars(select(UsageEvent)):
                event.created_at -= timedelta(**time)
            session.commit()

    def add_project(self, status=201, **options):
        return self.call("POST", "/projects", status, json=PROJECT, **options)

    def let_in(self, user="bob"):
        with self.sessions() as session:
            session.add(ProjectMember(project_id=self.env.project_id, user_id=user))
            session.commit()
        agree(self.env.client, headers={"X-User-Id": user})

    def statuses(self, actions):
        """Do them at the same moment, and return the status codes."""
        waiting = iter(actions)
        done = at_once(len(actions), lambda: next(waiting)().status_code)
        return sorted(done)

    def post(self, path, **options):
        return self.env.client.post(f"/api/v1{self.project}{path}", **options)

    def post_document(self, name="a.txt", content=b"Wheat grows.", **options):
        data = {"category": "research_context"}
        files = {"file": (name, content)}
        return self.post("/documents", files=files, data=data, **options)

    def general_run(self, ref):
        return {
            "datasetId": ref["datasetId"], "version": ref["version"],
            "methodologyId": None, "type": "general", "checks": ["missing_data"],
        }  # fmt: skip


@pytest.fixture
def limited(make_env):
    return lambda **limits: Limited(make_env(**limits))


@pytest.fixture
def lab(request, limited):
    """With the limits of ``@limits(...)``."""
    marker = request.node.get_closest_marker("limits")
    return limited(**(marker.kwargs if marker else {}))


limits = pytest.mark.limits


def test_the_limits_that_were_agreed():
    settings = Settings(_env_file=None)
    assert settings.max_projects_per_user == 25
    assert settings.max_storage_bytes_per_user == 1024**3
    assert settings.max_storage_bytes == 50 * 1024**3
    assert settings.max_uploads_per_hour == 60
    assert settings.max_runs_and_reports_per_hour == 60
    assert settings.max_explained_findings_per_day == 50
    assert settings.max_explained_findings_per_day_in_total == 500


# Projects


@limits(max_projects_per_user=3)
def test_projects(lab):
    for _ in range(2):  # there is one already
        lab.add_project()
    error = lab.add_project(status=409)
    assert error == {
        "code": "invalid",
        "message": "You have reached the limit of 3 projects. Delete one that you no "
        "longer need first.",
    }
    assert lab.count(Project) == 3
    lab.add_project(headers=BOB)  # everyone has their own
    lab.delete()
    lab.add_project()
    lab.add_project(status=409)


@limits(max_projects_per_user=4)
def test_projects_at_the_same_moment(lab):
    def add():
        return lab.env.client.post("/api/v1/projects", json=PROJECT)

    assert lab.statuses([add] * 8) == [201] * 3 + [409] * 5
    assert lab.count(Project) == 4


# Uploads


@limits(max_uploads_per_hour=3)
def test_uploads(lab):
    document = lab.upload("a.txt")
    lab.register()
    lab.work()
    lab.on(document, "POST", "/reprocess")  # as much work as a new file
    lab.work()
    before = lab.on(document), len(lab.env.stored_files()), lab.count(Job)
    message = "You have reached the limit of 3 files per hour. Try again later."
    refused = {"code": "unavailable", "message": message}
    assert lab.upload("b.txt", status=429) == refused
    assert lab.register("Other", status=429) == refused
    assert lab.on(document, "POST", "/reprocess", 429) == refused
    # Nothing happened.
    after = lab.on(document), len(lab.env.stored_files()), lab.count(Job)
    assert after == before
    assert after[0]["status"] == "needs_review"

    lab.let_in()
    assert lab.post_document(headers=BOB).status_code == 201
    lab.pass_time(minutes=59)
    lab.upload("b.txt", status=429)
    lab.pass_time(minutes=2)
    lab.upload("b.txt")


@limits(max_uploads_per_hour=2)
def test_deleting_does_not_start_the_count_again(lab):
    lab.on(lab.upload(), "DELETE", status=204)
    lab.upload()
    lab.delete()
    lab.work()
    lab.open_project()
    lab.upload(status=429)


@limits(max_uploads_per_hour=2)
def test_files_that_are_refused_do_not_count(lab):
    lab.upload("a.exe", status=422)
    lab.upload("a.pdf", b"not a pdf", status=422)
    lab.register(experimentId=None, status=422)
    assert lab.used() == []
    lab.upload()
    lab.on(lab.upload("b.txt"), "GET")
    lab.upload("c.txt", status=429)


@limits(max_uploads_per_hour=3)
def test_uploads_at_the_same_moment(lab):
    names = [f"{n}.txt" for n in range(8)]
    actions = [lambda name=name: lab.post_document(name) for name in names]
    assert lab.statuses(actions) == [201] * 3 + [429] * 5
    assert lab.count(Document) == lab.count(ProjectFile) == lab.count(Job) == 3
    assert len(lab.env.stored_files()) == 3


@limits(max_uploads_per_hour=2)
def test_the_first_endpoints_have_the_same_limit(lab):
    files = [(f"{n}.txt", b"Wheat grows.", "text/plain") for n in range(3)]
    response = lab.env.upload(*files)
    assert response.status_code == 207
    assert len(response.json()["accepted"]) == 2
    [rejected] = response.json()["rejected"]
    assert rejected["error"]["code"] == "upload_limit"


# Storage


@limits(max_storage_bytes_per_user=100)
def test_storage_of_one_person(lab, monkeypatch):
    first = lab.upload("a.txt", b"a" * 60)
    lab.upload("b.txt", b"b" * 40)  # exactly full
    with monkeypatch.context() as patch:
        # It is refused before anything is written.
        patch.setattr(LocalOriginalStorage, "save", lambda *_: pytest.fail("saved"))
        error = lab.upload("c.txt", b"c", status=409)
    assert error == {
        "code": "invalid",
        "message": "There is not enough storage left: you use 0 MB of 0 MB. Delete "
        "documents or projects that you no longer need first.",
    }
    assert (lab.count(ProjectFile), len(lab.env.stored_files())) == (2, 2)
    lab.let_in()
    assert lab.post_document(content=b"d" * 90, headers=BOB).status_code == 201

    lab.on(first, "DELETE", status=204)
    lab.upload("c.txt", b"c" * 61, status=409)
    lab.upload("c.txt", b"c" * 60)


@limits(max_storage_bytes=100)
def test_storage_of_everyone(lab, caplog):
    lab.let_in()
    lab.upload("a.txt", b"a" * 60)
    response = lab.post_document(content=b"b" * 41, headers=BOB)
    assert response.status_code == 503
    assert response.json() == {
        "code": "unavailable",
        "message": "TruSample can't store new files at the moment. Try again later.",
    }
    # Someone has to notice.
    assert "Limit for everyone reached kind=storage" in caplog.text
    assert lab.post_document(content=b"b" * 40, headers=BOB).status_code == 201


@limits(max_storage_bytes_per_user=100)
def test_storage_at_the_same_moment(lab, monkeypatch):
    # As if all were checked before any of them was saved.
    monkeypatch.setattr(UsageLimits, "check_upload", lambda *_: None)
    actions = [
        lambda n=n: lab.post_document(f"{n}.txt", b"x" * 30) for n in range(8)
    ]
    assert lab.statuses(actions) == [201] * 3 + [409] * 5
    assert lab.count(ProjectFile) == len(lab.env.stored_files()) == 3


def test_reports_use_storage(lab, ids):
    lab.written()
    with lab.sessions() as session:
        files = session.scalar(select(func.sum(ProjectFile.size_bytes)))
        files += session.scalar(select(func.sum(Dataset.rows_bytes)))
        size = session.scalar(select(Report.size_bytes))
        assert size > 0
        assert UsageLimits(session, lab.env.settings)._stored_bytes("alice") == (
            files + size
        )
        assert UsageLimits(session, lab.env.settings)._stored_bytes("bob") == 0
    lab.env.settings.max_storage_bytes_per_user = files + size
    error = lab.generate_report(status=409)
    assert "not enough storage" in error["message"]
    assert lab.count(Report) == 1
    lab.env.settings.max_storage_bytes_per_user += 1
    lab.generate_report()


@pytest.mark.parametrize(
    "size, text",
    [(0, "0 MB"), (12 * MB, "12 MB"), (1024 * MB, "1 GB"), (1536 * MB, "1.5 GB")],
)
def test_sizes_are_readable(size, text):
    assert _size(size) == text


# Runs and reports


@pytest.fixture
def ids(lab):
    lab.plan()
    lab.ref = lab.ready()
    return [finding["id"] for finding in lab.finished(lab.ref)["findings"]]


@limits(max_runs_and_reports_per_hour=3)
def test_runs_and_reports_count_together(lab, ids):
    lab.written()
    lab.finished(lab.ref)
    refused = {
        "code": "unavailable",
        "message": "You have reached the limit of 3 validation runs and reports per "
        "hour. Try again later.",
    }
    jobs = lab.count(Job)
    assert lab.start(lab.ref, status=429) == refused
    assert lab.generate_report(status=429) == refused
    assert (lab.count(DatasetRun), lab.count(Report)) == (2, 1)
    assert lab.count(Job) == jobs
    lab.upload("other.txt")  # that has a limit of its own
    lab.pass_time(minutes=61)
    # No number was wasted.
    assert lab.start(lab.ref)["id"] == "VR-0003"
    assert lab.generate_report()["id"] == "RP-0002"


@limits(max_runs_and_reports_per_hour=2)
def test_runs_at_the_same_moment(lab):
    refs = [lab.register(f"Yield {n}") for n in range(5)]
    lab.work()
    actions = [
        lambda ref=ref: lab.post("/validation-runs", json=lab.general_run(ref))
        for ref in refs
    ]
    assert lab.statuses(actions) == [201] * 2 + [429] * 3
    assert lab.count(DatasetRun) == 2


# Explanations


@limits(max_explained_findings_per_day=4)
def test_explained_findings_of_one_person(lab, claude, ids):  # noqa: F811
    lab.explained(ids[:3])
    lab.explained(ids[3:4])
    before = lab.explanations()
    # Doing it again also costs money.
    for finding_id in ids:
        error = lab.generate([finding_id], status=429)
        assert error == {
            "code": "unavailable",
            "message": "You have reached the limit of 4 explained findings per day. Try "
            "again later.",
        }
    lab.work()
    assert (lab.explanations(), len(claude.bodies)) == (before, 2)
    assert lab.used(UsageKind.EXPLANATION) == [3, 1]
    lab.pass_time(hours=23)
    lab.generate(ids[:1], status=429)
    lab.pass_time(hours=2)
    lab.explained(ids[:4])


@limits(max_explained_findings_per_day_in_total=4)
def test_explained_findings_of_everyone(lab, claude, ids, caplog):  # noqa: F811
    lab.explained(ids[:3])
    lab.let_in()
    # Bob has 50 of his own, but there is only one left for everyone.
    view = lab.generate(ids[3:], headers=BOB)
    assert states(view) == ["completed"] * 3 + ["generating", "not_generated"]
    assert view["leftOut"] == 1
    error = lab.generate(ids[4:], status=503, headers=BOB)
    assert error == {
        "code": "unavailable",
        "message": "Too many explanations were requested on this site today. Try again "
        "later.",
    }
    assert "Limit for everyone reached kind=explanation" in caplog.text


def asked(claude):  # noqa: F811
    """The findings in each request to Claude."""
    return [[issue["issue_id"] for issue in sent["issues"]] for sent in claude.sent]


@limits(max_explained_findings_per_day=7)
def test_only_as_many_findings_as_fit_are_explained(lab, claude):  # noqa: F811
    found = many(lab)
    view = lab.generate(found)
    assert states(view) == ["generating"] * 7 + ["not_generated"] * 5
    assert view["leftOut"] == 5
    lab.work()
    # Claude was asked about these, and no others.
    assert asked(claude) == [found[:5], found[5:7]]
    assert states(lab.explanations()) == ["completed"] * 7 + ["not_generated"] * 5
    assert lab.used(UsageKind.EXPLANATION) == [7]
    assert lab.count(ExplanationRequest) == 7
    lab.generate(found[7:], status=429)

    lab.pass_time(hours=25)
    view = lab.generate(found[7:])  # as the button does
    assert view["leftOut"] == 0
    lab.work()
    assert states(lab.explanations()) == ["completed"] * 12


@limits(max_explained_findings_per_day=5)
def test_asking_again_continues_with_the_others(lab, claude):  # noqa: F811
    found = many(lab)
    lab.explained(found[2:4])
    lab.pass_time(hours=25)
    # Those without an explanation come first.
    assert lab.generate(found[:8])["leftOut"] == 3
    lab.work()
    assert asked(claude)[-1] == found[:2] + found[4:7]
    lab.pass_time(hours=25)
    # Then those with the oldest one.
    assert lab.generate(found[:7])["leftOut"] == 2
    lab.work()
    assert set(found[2:4]) < set(asked(claude)[-1])
    versions = [len(item["versions"]) for item in lab.explanations()["explanations"]]
    assert sum(versions) == 12
    assert versions[2:4] == [2, 2]


@limits(max_explained_findings_per_day=4)
def test_what_an_outage_gives_back_fits_again(lab, claude):  # noqa: F811
    found = many(lab)
    respond = claude.respond
    claude.respond = lambda _: httpx.Response(529, json={})
    lab.explained(found)
    assert lab.used(UsageKind.EXPLANATION) == [0]
    claude.respond = respond
    assert lab.generate(found)["leftOut"] == 8


@pytest.mark.parametrize("everyone", [False, True])
def test_what_fits_at_the_same_moment(limited, everyone):
    name = "max_explained_findings_per_day" + ("_in_total" if everyone else "")
    lab = limited(**{name: 5})
    lab.env.app.state.claude._client = object()  # only the job uses it
    agree(lab.env.client)
    found = many(lab)
    users = ["alice", "bob", "cleo", "dan"] if everyone else ["alice"] * 4
    for user in set(users) - {"alice"}:
        lab.let_in(user)
    answers = []

    def ask(n):
        response = lab.post(
            "/validation-runs/VR-0001/explanations",
            json={"findingIds": found[3 * n : 3 * n + 3]},
            headers={"X-User-Id": users[n]},
        )
        answers.append((response.status_code, response.json().get("leftOut")))
        return response

    lab.statuses([lambda n=n: ask(n) for n in range(4)])
    refused = 503 if everyone else 429
    # Three, then the last two, then nothing.
    assert sorted(answers, key=str) == [
        (202, 0), (202, 1), (refused, None), (refused, None),
    ]  # fmt: skip
    assert lab.count(ExplanationRequest) == 5
    assert sorted(lab.used(UsageKind.EXPLANATION)) == [2, 3]


@pytest.mark.parametrize("everyone", [False, True])
def test_explanations_at_the_same_moment(limited, everyone):
    name = "max_explained_findings_per_day" + ("_in_total" if everyone else "")
    lab = limited(**{name: 5})
    lab.env.app.state.claude._client = object()  # it is only asked by the job
    agree(lab.env.client)
    found = many(lab)
    users = [f"user{n}" for n in range(12)] if everyone else ["alice"] * 12
    for user in set(users) - {"alice"}:
        lab.let_in(user)
    url = "/validation-runs/VR-0001/explanations"
    actions = [
        lambda f=f, user=user: lab.post(
            url, json={"findingIds": [f]}, headers={"X-User-Id": user}
        )
        for f, user in zip(found, users)
    ]
    refused = 503 if everyone else 429
    assert lab.statuses(actions) == [202] * 5 + [refused] * 7
    assert lab.count(ExplanationRequest) == 5
    assert lab.used(UsageKind.EXPLANATION) == [1] * 5


def test_an_outage_gives_back_what_claude_did_not_do(lab, claude):  # noqa: F811
    found = many(lab)
    respond = claude.respond

    def fail_second(content):
        return httpx.Response(529, json={}) if len(claude.bodies) == 2 else respond(content)

    claude.respond = fail_second
    assert states(lab.explained(found)) == ["completed"] * 5 + ["failed"] * 7
    assert lab.used(UsageKind.EXPLANATION) == [5]


def test_a_timeout_gives_back_only_what_was_not_asked(lab, claude):  # noqa: F811
    found = many(lab)

    def time_out(content):
        raise httpx.ReadTimeout("slow")

    claude.respond = time_out
    assert states(lab.explained(found)) == ["failed"] * 12
    assert len(claude.bodies) == 1
    assert lab.used(UsageKind.EXPLANATION) == [5]  # Claude may have worked on these


def test_an_unusable_answer_was_still_paid_for(lab, claude, ids):  # noqa: F811
    claude.write = lambda content: []
    assert states(lab.explained(ids)) == ["failed"] * 5
    assert lab.used(UsageKind.EXPLANATION) == [5]


@limits(max_explained_findings_per_day_in_total=0)
def test_explanations_can_be_turned_off_for_everyone(lab, claude, ids):  # noqa: F811
    lab.generate(ids[:1], status=503)


# What is kept


def test_only_the_last_day_is_kept_and_no_research(lab):
    lab.upload("secret.txt")
    lab.pass_time(hours=25)
    lab.upload("other.txt")
    with lab.sessions() as session:
        [event] = session.scalars(select(UsageEvent))
        assert (event.user_id, event.kind, event.amount) == (
            "alice",
            UsageKind.UPLOAD,
            1,
        )
        assert utc_now() - event.created_at.replace(tzinfo=utc_now().tzinfo) < (
            timedelta(minutes=1)
        )


def test_a_refusal_is_not_an_error_in_the_log(limited, caplog):
    caplog.set_level(logging.INFO, logger="app")
    lab = limited(max_uploads_per_hour=1)
    lab.upload("secret.txt")
    lab.upload("secret2.txt", status=429)
    assert not [r for r in caplog.records if r.levelno >= logging.ERROR]
    assert "secret" not in caplog.text


def test_counting_waits_for_whoever_is_counting(lab):
    """The second one sees what the first one saved."""
    limits = lab.env.settings.model_copy(update={"max_uploads_per_hour": 1})
    with lab.sessions() as first:
        UsageLimits(first, limits).add_reading("alice")

        def second():
            with lab.sessions() as session:
                try:
                    UsageLimits(session, limits).add_reading("alice")
                    session.commit()
                except LimitError as error:
                    return error.code
                return "accepted"

        def commit():
            time.sleep(0.3)
            first.commit()

        actions = iter([second, commit])
        assert "upload_limit" in at_once(2, lambda: next(actions)())


def test_a_refused_reprocessing_leaves_the_document_as_it_was(lab):
    """Reprocessing sets the status and is then refused in the same transaction."""
    document = lab.processed()
    lab.env.settings.max_uploads_per_hour = 1
    lab.on(document, "POST", "/reprocess", 429)
    with lab.sessions() as session:
        assert session.scalar(select(Document.status)) is DocumentStatus.NEEDS_REVIEW
