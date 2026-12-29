"""Explanations in groups: whose turn it is, and what happens if something stops between."""

import threading
import time
import uuid
from types import SimpleNamespace

import anthropic
import httpx2 as httpx
import pytest
from conftest import agree
from fastapi.testclient import TestClient
from pydantic import ValidationError
from sqlalchemy import select, update
from test_v1_consent import WITHDRAWN, Consenting
from test_v1_datasets import YIELD, at_once
from test_v1_documents import BOB
from test_v1_explanations import claude, many, states  # noqa: F401
from test_v1_project_deletion import Deleting

from app.config import Settings
from app.database.models import FindingExplanation, Job, JobStatus, utc_now
from app.explanation.client import ClaudeClient, ClaudeError
from app.explanation.consent import Consent, ConsentService
from app.explanation.findings import EXPLAIN_FINDINGS, FindingExplanationService
from app.jobs.queue import JobKind, JobQueue
from app.jobs.worker import MAX_ATTEMPTS, JobWorker

INTERRUPTED = (
    "The server stopped while Claude was being asked, so there is no explanation. The"
    " finding was not sent again. Try again."
)


class Stopped(BaseException):
    """As if the server had stopped."""


class Groups(Deleting, Consenting):
    def another_server(self, **options):
        return JobWorker(self.sessions, self.env.app.state.jobs, **options)

    def lose_leases(self):
        """As after a minute without a sign of life."""
        with self.sessions() as session:
            session.execute(
                update(Job)
                .where(Job.status == JobStatus.RUNNING)
                .values(lease_expires_at=utc_now().replace(year=2000))
            )
            session.commit()

    def work_after_stops(self):
        """Whenever a server stops, another one goes on. Return how many stopped."""
        for count in range(20):
            worker = self.another_server()
            try:
                while worker.run_next():
                    pass
                return count
            except Stopped:
                self.lose_leases()
        raise AssertionError("It never ends")

    def explain_jobs(self):
        with self.sessions() as session:
            return session.scalars(
                select(Job).where(Job.kind == EXPLAIN_FINDINGS).order_by(Job.created_at)
            ).all()

    def assert_settled(self, claude, *, used):  # noqa: F811
        """Nothing was sent twice, nothing waits forever, and the count is right."""
        sent = [issue for group in sent_ids(claude) for issue in group]
        assert len(sent) == len(set(sent))
        assert "generating" not in states(self.explanations())
        ended = {JobStatus.COMPLETED, JobStatus.FAILED}
        assert {job.status for job in self.explain_jobs()} <= ended
        assert sum(self.used()) == used


def sent_ids(claude):  # noqa: F811
    return [[issue["issue_id"] for issue in sent["issues"]] for sent in claude.sent]


@pytest.fixture
def lab(env):
    return Groups(env)


def on_call(monkeypatch, name, number, action, *, after=False):
    """Do something the nth time that a step of the service is about to run, or ended."""
    real, calls = getattr(FindingExplanationService, name), []

    def step(self, *args):
        calls.append(name)
        if after:
            result = real(self, *args)
        if len(calls) == number:
            action()
        return result if after else real(self, *args)

    monkeypatch.setattr(FindingExplanationService, name, step)


def stop():
    raise Stopped


# One group for each job


def test_every_group_is_a_job_of_the_person_who_asked(lab, claude):  # noqa: F811
    ids = many(lab)
    lab.generate(ids)
    worker, seen = lab.another_server(lane="explanations"), []
    while worker.run_next():
        seen.append(states(lab.explanations()).count("completed"))
        waiting = [j for j in lab.explain_jobs() if j.status is JobStatus.QUEUED]
        assert len(waiting) == (len(seen) < 3)
    assert seen == [5, 10, 12]
    assert sent_ids(claude) == [ids[:5], ids[5:10], ids[10:]]
    assert [(j.user_id, j.payload["group"]) for j in lab.explain_jobs()] == [
        ("alice", 1), ("alice", 2), ("alice", 3),
    ]  # fmt: skip
    lab.assert_settled(claude, used=12)


def test_all_slow_jobs_know_whose_they_are(lab, claude):  # noqa: F811
    lab.let_in_bob()
    agree(lab.env.client, headers=BOB)
    ref = lab.dataset(YIELD)
    run = lab.start(ref, "general", headers=BOB)
    lab.work()
    ids = [finding["id"] for finding in lab.run(run, "/results")["findings"]]
    lab.generate(ids, headers=BOB)
    lab.generate_report(headers=BOB)
    with lab.sessions() as session:
        owners = dict(session.execute(select(Job.kind, Job.user_id)).all())
    slow = ("validate_dataset", "write_report", EXPLAIN_FINDINGS)
    assert [owners[kind] for kind in slow] == ["bob"] * 3


def test_a_job_from_before_there_were_groups(lab, claude):  # noqa: F811
    lab.generate(many(lab))
    with lab.sessions() as session:
        [job] = session.scalars(select(Job).where(Job.kind == EXPLAIN_FINDINGS))
        payload = {"batch_id": job.payload["batch_id"]}
        session.delete(job)
        session.flush()
        lab.env.app.state.jobs.add(session, EXPLAIN_FINDINGS, payload)
        session.commit()
    lab.work()
    assert states(lab.explanations()) == ["completed"] * 12
    lab.assert_settled(claude, used=12)


# Turns


def test_others_get_a_turn_between_the_groups(lab, claude):  # noqa: F811
    ids = many(lab)
    lab.let_in_bob()
    agree(lab.env.client, headers=BOB)
    lab.generate(ids[:10])
    lab.generate(ids[10:], headers=BOB)
    worker = lab.another_server(lane="explanations")
    while worker.run_next():
        pass
    assert sent_ids(claude) == [ids[:5], ids[10:], ids[5:10]]


def test_one_person_never_has_two_requests_at_the_same_time(lab, claude):  # noqa: F811
    ids = many(lab)
    lab.generate(ids[:6])
    lab.generate(ids[6:])
    answer, running, most = claude.respond, [], []

    def respond(content):
        running.append(1)
        most.append(len(running))
        time.sleep(0.05)
        running.pop()
        return answer(content)

    claude.respond = respond
    workers = [
        lab.another_server(lane="explanations", threads=2, poll_seconds=0.01)
        for _ in range(2)
    ]
    for worker in workers:
        worker.start()
    wait_until(lambda: "generating" not in states(lab.explanations()))
    for worker in workers:
        worker.stop()
    assert max(most) == 1
    assert states(lab.explanations()) == ["completed"] * 12
    lab.assert_settled(claude, used=12)


def wait_until(condition, seconds=40):
    end = time.monotonic() + seconds
    while not condition():
        assert time.monotonic() < end, "It took too long"
        time.sleep(0.05)


def test_nothing_else_waits_for_claude(lab, claude):  # noqa: F811
    """Both workers for explanations are busy, one with work of the same person."""
    ids = many(lab)
    lab.let_in_bob()
    agree(lab.env.client, headers=BOB)
    emails = []
    lab.env.app.state.jobs.register(
        "email", JobKind(lambda *_: emails.append(1), lambda *_: None, "email")
    )
    lab.generate(ids[:6])
    lab.generate(ids[6:], headers=BOB)
    answer, go_on = claude.respond, threading.Event()

    def respond(content):
        assert go_on.wait(60)
        return answer(content)

    claude.respond = respond
    try:
        with TestClient(lab.env.app):
            wait_until(lambda: len(claude.bodies) == 2)
            other = lab.call("POST", "/projects", 201, json={
                "name": "Other", "description": "", "category": "Biology",
                "status": "active",
            })["id"]  # fmt: skip
            lab.call("DELETE", f"/projects/{other}", 204)
            document = lab.upload("while.txt")
            ref = lab.register("While")
            wait_until(lambda: lab.of(ref)["dataset"]["status"] == "processed")
            run = lab.start(ref, "general")
            wait_until(lambda: lab.run(run)["status"] == "completed")
            report = lab.generate_report("validation")
            wait_until(lambda: lab.report(report["id"])["status"] == "ready")
            with lab.sessions() as session:
                lab.env.app.state.jobs.add(session, "email", {}, user_id="alice")
                session.commit()

            def others_ended():
                with lab.sessions() as session:
                    left = session.scalars(
                        select(Job.kind).where(
                            Job.status.in_((JobStatus.QUEUED, JobStatus.RUNNING))
                        )
                    ).all()
                return set(left) == {EXPLAIN_FINDINGS}

            wait_until(others_ended)
            assert emails == [1]
            assert document["id"] in [d["id"] for d in lab.list()]
            assert states(lab.explanations()) == ["generating"] * 12
            go_on.set()
            wait_until(lambda: "generating" not in states(lab.explanations()))
    finally:
        go_on.set()
    assert states(lab.explanations()) == ["completed"] * 12
    lab.assert_settled(claude, used=12)


@pytest.mark.parametrize("value, is_right", [("1", True), ("0", False), ("17", False)])
def test_the_number_of_workers_can_be_set(monkeypatch, value, is_right):
    assert Settings(_env_file=None, environment="development").explanation_workers == 2
    monkeypatch.setenv("TRUSAMPLE_EXPLANATION_WORKERS", value)
    if is_right:
        settings = Settings(_env_file=None, environment="development")
        assert settings.explanation_workers == int(value)
    else:
        with pytest.raises(ValidationError):
            Settings(_env_file=None, environment="development")


# A server that stops


@pytest.mark.parametrize("group", [1, 2, 3])
@pytest.mark.parametrize(
    "step, after, is_sent",
    [
        ("_waiting", False, False),
        ("_start", False, False),
        ("_start", True, True),  # nobody can know whether it was sent
        ("_ask", True, True),
        ("_save", False, True),
        ("_save", True, False),  # everything is saved, only the job has not ended
    ],
)
def test_a_server_that_stops(lab, claude, monkeypatch, group, step, after, is_sent):  # noqa: F811
    ids = many(lab)
    lab.generate(ids)
    on_call(monkeypatch, step, group, stop, after=after)
    assert lab.work_after_stops() == 1
    sizes = [5, 5, 2]
    expected = [
        "failed" if is_sent and number == group else "completed"
        for number, size in enumerate(sizes, start=1)
        for _ in range(size)
    ]
    assert states(lab.explanations()) == expected
    assert set(lab.reasons()) == ({None, INTERRUPTED} if is_sent else {None})
    assert lab.count(FindingExplanation) == expected.count("completed")
    lab.assert_settled(claude, used=12)

    failed = [i for i, state in zip(ids, expected, strict=True) if state == "failed"]
    if failed:  # the researcher can ask again
        lab.generate(failed)
        lab.work()
        assert states(lab.explanations()) == ["completed"] * 12


def test_servers_that_stop_all_the_time(lab, claude, monkeypatch):  # noqa: F811
    """Those that were not sent are given back after the last attempt."""
    ids = many(lab)
    lab.explained(ids[:1])
    lab.generate(ids)
    monkeypatch.setattr(FindingExplanationService, "_start", lambda *_: stop())
    assert lab.work_after_stops() == MAX_ATTEMPTS
    assert len(claude.bodies) == 1
    assert states(lab.explanations()) == ["failed"] * 12
    lab.assert_settled(claude, used=1)


def test_a_job_that_is_given_up_after_it_was_saved(lab, claude, monkeypatch):  # noqa: F811
    """Its next group must neither fail nor be given back."""
    lab.generate(many(lab))
    on_call(monkeypatch, "_save", 1, stop, after=True)
    with pytest.raises(Stopped):
        lab.another_server().run_next()
    lab.lose_leases()
    with lab.sessions() as session:
        session.execute(
            update(Job)
            .where(Job.status == JobStatus.RUNNING)
            .values(attempts=MAX_ATTEMPTS)
        )
        session.commit()
    lab.another_server().run_next()
    lab.work()
    assert JobStatus.FAILED in {job.status for job in lab.explain_jobs()}
    assert states(lab.explanations()) == ["completed"] * 12
    lab.assert_settled(claude, used=12)


# A server that was only frozen, while another one took over


@pytest.mark.parametrize("groups", [1, 2, 9])
def test_frozen_while_claude_answers(lab, claude, caplog, groups):  # noqa: F811
    lab.generate(many(lab))
    answer = claude.respond

    def respond(content):
        if len(claude.bodies) == 1:
            lab.lose_leases()
            other = lab.another_server()
            for _ in range(groups):
                other.run_next()
        return answer(content)

    claude.respond = respond
    lab.work()
    assert states(lab.explanations()) == ["failed"] * 5 + ["completed"] * 7
    assert "Job failed" not in caplog.text  # it has nothing to save or to add
    lab.assert_settled(claude, used=12)


@pytest.mark.parametrize("groups", [1, 2, 9])
def test_frozen_before_the_group_is_marked(lab, claude, monkeypatch, groups):  # noqa: F811
    lab.generate(many(lab))

    def others():
        lab.lose_leases()
        other = lab.another_server()
        for _ in range(groups):
            other.run_next()

    on_call(monkeypatch, "_start", 1, others)
    lab.work()
    assert states(lab.explanations()) == ["completed"] * 12
    lab.assert_settled(claude, used=12)


def test_waking_up_while_the_other_one_asks_claude(lab, claude, monkeypatch):  # noqa: F811
    """It read what is waiting only after the other one had marked its group."""
    lab.generate(many(lab))
    [job] = lab.explain_jobs()
    batch = uuid.UUID(job.payload["batch_id"])
    run = lab.env.app.state.jobs.kinds[EXPLAIN_FINDINGS].run
    answer = claude.respond
    monkeypatch.setattr(  # it had looked before
        FindingExplanationService, "_fail_interrupted", lambda *_: False
    )

    def respond(content):
        if len(claude.bodies) == 1:
            with lab.sessions() as session:
                run(session, {"batch_id": str(batch), "group": 1})
            assert len(claude.bodies) == 1  # one group at a time
        return answer(content)

    claude.respond = respond
    lab.work()
    assert states(lab.explanations()) == ["completed"] * 12
    assert [len(group) for group in sent_ids(claude)] == [5, 5, 2]
    lab.assert_settled(claude, used=12)


def test_an_old_job_does_not_disturb_the_next_group(lab, claude):  # noqa: F811
    lab.generate(many(lab))
    [job] = lab.explain_jobs()
    run = lab.env.app.state.jobs.kinds[EXPLAIN_FINDINGS].run
    answer = claude.respond

    def respond(content):
        if len(claude.bodies) == 2:
            with lab.sessions() as session:
                run(session, job.payload)
        return answer(content)

    claude.respond = respond
    lab.work()
    assert states(lab.explanations()) == ["completed"] * 12
    lab.assert_settled(claude, used=12)


def test_many_servers_with_the_same_job(lab, claude):  # noqa: F811
    lab.generate(many(lab))
    [job] = lab.explain_jobs()
    run = lab.env.app.state.jobs.kinds[EXPLAIN_FINDINGS].run

    def work():
        with lab.sessions() as session:
            run(session, job.payload)

    at_once(4, work)
    lab.work()
    lab.assert_settled(claude, used=12)


# Errors


@pytest.mark.parametrize("group", [1, 2])
def test_an_error_before_sending_gives_the_rest_back(lab, claude, monkeypatch, group):  # noqa: F811
    lab.generate(many(lab))
    on_call(monkeypatch, "_prepare", group, lambda: 1 / 0)
    lab.work()
    done = 5 * (group - 1)
    assert states(lab.explanations()) == ["completed"] * done + ["failed"] * (12 - done)
    lab.assert_settled(claude, used=done)


def test_an_error_after_sending_gives_back_only_the_others(lab, claude, monkeypatch):  # noqa: F811
    """The next job can't be added, so nothing of this group is saved either."""
    lab.generate(many(lab))
    real = JobQueue.add

    def add(self, session, name, payload, **options):
        if payload.get("group") == 2:
            raise RuntimeError
        return real(self, session, name, payload, **options)

    monkeypatch.setattr(JobQueue, "add", add)
    lab.work()
    assert states(lab.explanations()) == ["failed"] * 12
    assert lab.count(FindingExplanation) == 0
    lab.assert_settled(claude, used=5)


def test_a_key_that_is_removed_between_the_groups(lab, claude):  # noqa: F811
    lab.generate(many(lab))
    lab.worker.run_next()
    lab.env.app.state.claude._client = None
    lab.work()
    assert states(lab.explanations()) == ["completed"] * 5 + ["failed"] * 7
    lab.assert_settled(claude, used=5)


@pytest.mark.parametrize("problem", ["timeout", "dropped", 429, 500, 529])
def test_nothing_is_repeated_automatically(lab, problem):
    """By the real SDK, with the settings of the real client."""
    sent = []

    def handle(request):
        sent.append(request)
        if problem == "timeout":
            raise httpx.ReadTimeout("slow", request=request)
        if problem == "dropped":
            raise httpx.ReadError("gone", request=request)
        return httpx.Response(problem, json={})

    key = SimpleNamespace(get_secret_value=lambda: "k-test")
    client = ClaudeClient(
        lab.env.settings.model_copy(update={"anthropic_api_key": key}),
        anthropic.DefaultHttpxClient(transport=httpx.MockTransport(handle)),
    )
    with pytest.raises(ClaudeError):
        client.ask("instructions", "content", consent=Consent("alice"))
    assert len(sent) == 1


# Consent


@pytest.mark.parametrize("agrees_again", [False, True])
def test_withdrawing_between_the_groups(lab, claude, agrees_again):  # noqa: F811
    ids = many(lab)
    lab.generate(ids)
    lab.worker.run_next()
    lab.withdraw()
    if agrees_again:  # that is for new requests
        lab.agree()
    lab.work()
    assert states(lab.explanations()) == ["completed"] * 5 + ["failed"] * 7
    assert lab.reasons()[5:] == [WITHDRAWN] * 7
    lab.assert_settled(claude, used=5)
    if agrees_again:
        assert states(lab.explained(ids[5:])) == ["completed"] * 12


def test_withdrawing_and_agreeing_while_claude_answers(lab, claude):  # noqa: F811
    lab.generate(many(lab))
    answer = claude.respond

    def respond(content):
        lab.withdraw()
        lab.agree()
        return answer(content)

    claude.respond = respond
    lab.work()
    assert states(lab.explanations()) == ["completed"] * 5 + ["failed"] * 7
    lab.assert_settled(claude, used=5)


def test_withdrawing_at_the_moment_of_sending(lab, claude, monkeypatch):  # noqa: F811
    """Whoever comes first makes the other one wait, so it counts from then on."""
    lab.generate(many(lab))
    real, late = ConsentService.find_since, []

    def find(self, *args):
        found = real(self, *args)
        if not late:
            late.append(threading.Thread(target=lab.withdraw))
            late[0].start()
            time.sleep(0.3)
            assert late[0].is_alive()
        return found

    monkeypatch.setattr(ConsentService, "find_since", find)
    lab.worker.run_next()
    late[0].join(20)
    lab.work()
    assert states(lab.explanations()) == ["completed"] * 5 + ["failed"] * 7
    lab.assert_settled(claude, used=5)


# Deletion


def test_deleting_the_project_between_the_groups(lab, claude):  # noqa: F811
    lab.generate(many(lab))
    lab.worker.run_next()
    lab.delete()
    lab.work()
    assert len(claude.bodies) == 1
    assert {job.status for job in lab.explain_jobs()} == {JobStatus.COMPLETED}


@pytest.mark.parametrize("step", ["_start", "_save"])
def test_deleting_the_project_during_a_group(lab, claude, monkeypatch, step):  # noqa: F811
    lab.generate(many(lab))
    on_call(monkeypatch, step, 1, lab.delete)
    lab.work()
    assert len(claude.bodies) == (step == "_save")
    assert {job.status for job in lab.explain_jobs()} == {JobStatus.COMPLETED}
    assert lab.count(FindingExplanation) == 0
