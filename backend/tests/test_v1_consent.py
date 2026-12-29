"""Consent to AI explanations: nothing reaches Claude without it, whoever asks and how."""

import json
import logging
import re
from pathlib import Path

import pytest
from conftest import agree
from sqlalchemy import delete, select
from test_v1_account_deletion import person
from test_v1_accounts import (  # noqa: F401
    ANA,
    BEN,
    FRONTEND,
    accounts,
    fast,
    make_accounts,
)
from test_v1_datasets import at_once
from test_v1_documents import BOB, TIME
from test_v1_explanations import NOTES, Explaining, claude, ids, states  # noqa: F401

import app
from app.database.models import (
    AiConsent,
    ExplanationRequest,
    FindingExplanation,
    Job,
    ProjectMember,
    UsageEvent,
    UsageKind,
)
from app.explanation import consent as consent_module
from app.explanation import findings as findings_module
from app.explanation.consent import CONSENT_VERSION

# ruff: noqa: F811  (fixtures are used by name)

URL = "/ai-consent"
NOT_GIVEN = {"version": CONSENT_VERSION, "givenAt": None}
REFUSED = {
    "code": "forbidden",
    "message": "Nothing was sent to Anthropic, because you have not agreed to it. Agree "
    "first to use AI explanations.",
}
WITHDRAWN = (
    "The consent to AI explanations was withdrawn, so this finding was not sent to"
    " Anthropic."
)


class Consenting(Explaining):
    def consent(self, **options):
        return self.call("GET", URL, **options)

    def agree(self, version=CONSENT_VERSION, status=200, **options):
        return self.call("PUT", URL, status, json={"version": version}, **options)

    def withdraw(self, **options):
        return self.call("DELETE", URL, **options)

    def used(self):
        with self.sessions() as session:
            return session.scalars(
                select(UsageEvent.amount).where(UsageEvent.kind == UsageKind.EXPLANATION)
            ).all()

    def reasons(self):
        return [item["failureReason"] for item in self.explanations()["explanations"]]

    def let_in_bob(self):
        with self.sessions() as session:
            session.add(ProjectMember(project_id=self.env.project_id, user_id="bob"))
            session.commit()


@pytest.fixture
def lab(env):
    return Consenting(env)


def never(lab, monkeypatch):
    with lab.sessions() as session:
        session.execute(delete(AiConsent))
        session.commit()


def withdrawn(lab, monkeypatch):
    lab.withdraw()


def outdated(lab, monkeypatch):
    monkeypatch.setattr(consent_module, "CONSENT_VERSION", CONSENT_VERSION + 1)


# Nothing is sent without consent


@pytest.mark.parametrize("prepare", [never, withdrawn, outdated])
def test_a_direct_request_is_refused_without_consent(lab, claude, ids, monkeypatch, prepare):
    prepare(lab, monkeypatch)
    before = lab.explanations(), lab.activity(), lab.count(Job)
    assert lab.generate(ids, status=403) == REFUSED
    assert lab.generate(ids[:1], status=403) == REFUSED
    lab.work()
    # Reading still works, and nothing was queued, counted or recorded.
    assert (lab.explanations(), lab.activity(), lab.count(Job)) == before
    assert lab.count(ExplanationRequest) == 0
    assert lab.used() == []
    assert claude.bodies == []


def test_consent_is_only_for_the_person_who_gave_it(lab, claude, ids):
    lab.let_in_bob()
    assert lab.consent()["givenAt"]
    assert lab.consent(headers=BOB) == NOT_GIVEN
    assert lab.generate(ids, status=403, headers=BOB) == REFUSED
    lab.agree(headers=BOB)
    lab.withdraw()  # Alice's, not Bob's
    lab.generate(ids, headers=BOB)
    lab.work()
    assert len(claude.bodies) == 1


@pytest.mark.parametrize("consent", [None, True, "alice"])
def test_the_client_itself_refuses(claude, lab, consent):
    client = lab.env.app.state.claude
    with pytest.raises(TypeError):
        client.ask("Explain", "{}")
    with pytest.raises(TypeError):
        client.ask("Explain", "{}", consent=consent)
    assert claude.bodies == []


def test_no_other_code_can_reach_claude():
    """Whoever adds a way around the consent must change this test first."""
    root = Path(app.__file__).parent
    code = {
        path.relative_to(root).as_posix(): path.read_text(encoding="utf-8")
        for path in root.rglob("*.py")
    }

    def using(pattern):
        return {name for name, text in code.items() if re.search(pattern, text)}

    assert using(r"\bimport anthropic|\bfrom anthropic") == {"explanation/client.py"}
    assert using(r"messages\.(create|stream|parse)") == {"explanation/client.py"}
    assert using(r"\bConsent\(") == {"explanation/consent.py"}
    assert using(r"claude\.ask\(") == {
        "explanation/findings.py", "explanation/service.py",
    }  # fmt: skip


# Giving and withdrawing it


def test_giving_and_withdrawing(lab):
    assert lab.consent() == NOT_GIVEN
    given = lab.agree()
    assert TIME.fullmatch(given["givenAt"])
    assert lab.agree() == lab.consent() == given  # the first time counts
    assert lab.withdraw() == lab.withdraw() == lab.consent() == NOT_GIVEN
    lab.agree()
    with lab.sessions() as session:
        records = session.scalars(select(AiConsent).order_by(AiConsent.given_at)).all()
    # What happened before is kept.
    assert [(r.user_id, r.version, r.ended_at is None) for r in records] == [
        ("alice", CONSENT_VERSION, False), ("alice", CONSENT_VERSION, True),
    ]  # fmt: skip


@pytest.mark.parametrize("version", [CONSENT_VERSION - 1, CONSENT_VERSION + 1])
def test_nobody_agrees_to_a_text_they_have_not_seen(lab, version):
    assert lab.agree(version, status=409) == {
        "code": "invalid",
        "message": "This information has changed. Reload the page and read it again.",
    }
    for body in ({}, {"version": None}, {"version": "x"}, {"version": 1, "userId": "bob"}):
        lab.call("PUT", URL, 422, json=body)
    assert lab.count(AiConsent) == 0


def test_a_new_text_needs_new_consent(lab, claude, ids, monkeypatch):
    outdated(lab, monkeypatch)
    lab.generate(ids, status=403)
    lab.agree(CONSENT_VERSION + 1)
    lab.generate(ids)
    lab.work()
    assert len(claude.bodies) == 1
    with lab.sessions() as session:
        records = session.scalars(select(AiConsent).order_by(AiConsent.version)).all()
    assert [r.ended_at is None for r in records] == [False, True]


# Withdrawing it during the work


@pytest.mark.parametrize("prepare", [never, withdrawn, outdated])
def test_waiting_findings_are_not_sent(lab, claude, ids, monkeypatch, prepare):
    lab.explained(ids[:1])
    lab.generate(ids)
    prepare(lab, monkeypatch)
    lab.work()
    assert len(claude.bodies) == 1  # only what was asked before
    view = lab.explanations()
    assert states(view) == ["failed"] * 5
    assert lab.reasons() == [WITHDRAWN] * 5
    assert len(view["explanations"][0]["versions"]) == 1  # stays
    assert lab.used() == [1, 0]  # nothing is counted for what was not sent


def test_the_rest_is_not_sent(lab, claude, ids, monkeypatch):
    """What is already on its way can't be called back."""
    monkeypatch.setattr(findings_module, "FINDINGS_PER_REQUEST", 2)
    answer = claude.respond

    def respond(content):
        lab.withdraw()
        return answer(content)

    claude.respond = respond
    lab.generate(ids)
    lab.work()
    assert len(claude.bodies) == 1
    assert states(lab.explanations()) == ["completed"] * 2 + ["failed"] * 3
    assert lab.reasons() == [None] * 2 + [WITHDRAWN] * 3
    assert lab.used() == [2]

    claude.respond = answer
    lab.generate(ids[2:], status=403)
    lab.agree()
    assert set(states(lab.explained(ids[2:]))) == {"completed"}


def test_withdrawing_while_requesting(lab, claude, ids):
    for _ in range(5):
        agree(lab.env.client)
        actions = iter([
            lambda: ("ask", lab.env.client.post(
                f"/api/v1{lab.url()}", json={"findingIds": ids}).status_code),
            lambda: ("withdraw", lab.env.client.delete(f"/api/v1{URL}").status_code),
        ])  # fmt: skip
        answers = dict(at_once(2, lambda: next(actions)()))
        assert answers["withdraw"] == 200
        assert answers["ask"] in (202, 403)
        lab.work()
    # Whoever was first, it was withdrawn before the work began.
    assert claude.bodies == []
    assert lab.count(FindingExplanation) == 0


# With accounts


def test_only_the_person_can_give_it(accounts):
    ana = person(accounts, ANA)
    stranger = accounts.browser()
    for method in ("GET", "PUT", "DELETE"):
        body = {"json": {"version": 1}} if method == "PUT" else {}
        response = stranger.request(method, f"/api/v1{URL}", **body)
        assert response.status_code == 401
        if method != "GET":
            headers = {"Origin": "https://evil.example"}
            ana.call(method, URL, 403, headers=headers, **body)
    assert accounts.count(AiConsent) == 0
    ana.call("PUT", URL, json={"version": 1}, headers={"Origin": FRONTEND})
    with accounts.sessions() as session:
        [record] = session.scalars(select(AiConsent))
    assert record.user_id == ana.id


def test_giving_it_many_times_at_once(accounts):
    ana = person(accounts, ANA)
    url, body = f"/api/v1{URL}", {"version": 1}
    results = at_once(8, lambda: ana.browser.put(url, json=body).status_code)
    assert results == [200] * 8
    assert accounts.count(AiConsent) == 1


def test_it_goes_with_the_account(accounts):
    ana, ben = person(accounts, ANA), person(accounts, BEN)
    for someone in (ana, ben):
        agree(someone.browser)
        someone.call("DELETE", URL)
        agree(someone.browser)
    ana.leave()
    with accounts.sessions() as session:
        owners = session.scalars(select(AiConsent.user_id)).all()
    assert owners == [ben.id] * 2


def test_an_account_that_was_just_deleted_can_not_give_it(accounts, monkeypatch):
    ana = person(accounts, ANA)
    real = consent_module.lock_account

    def late(session, account_id):
        monkeypatch.setattr(consent_module, "lock_account", real)
        ana.leave()
        return real(session, account_id)

    monkeypatch.setattr(consent_module, "lock_account", late)
    ana.call("PUT", URL, 401, json={"version": 1})
    assert accounts.count(AiConsent) == 0


def test_work_for_a_deleted_account_stops_in_a_shared_project(accounts, claude_for, monkeypatch):
    ana, ben = person(accounts, ANA), person(accounts, BEN)
    ana.share_with(ben.id)
    _, findings, _ = ana.fill()
    sent = claude_for(ana)
    ana.generate(findings)
    ana.leave(own=0, shared=1)
    accounts.work()
    assert sent.bodies == []


def test_an_account_deleted_between_the_groups(accounts, claude_for, monkeypatch):
    monkeypatch.setattr(findings_module, "FINDINGS_PER_REQUEST", 1)
    ana, ben = person(accounts, ANA), person(accounts, BEN)
    ana.share_with(ben.id)
    _, findings, _ = ana.fill()
    sent = claude_for(ana)
    ana.generate(findings)
    ana.worker.run_next()
    ana.leave(own=0, shared=1)
    accounts.work()
    assert len(sent.bodies) == 1
    with ana.sessions() as session:
        found = session.scalars(select(ExplanationRequest.status)).all()
        used = session.scalars(
            select(UsageEvent.amount).where(UsageEvent.kind == UsageKind.EXPLANATION)
        ).all()
    assert sorted(status.value for status in found) == ["completed"] + ["failed"] * (
        len(findings) - 1
    )
    assert used == [1]


@pytest.fixture
def claude_for():
    def build(someone):
        return claude.__wrapped__(someone)

    return build


# What people agree to


def test_exactly_what_is_sent(lab, claude):
    """If this fails because something new is sent, change the text that people agree to
    (ai-disclosure.tsx and the privacy policy) and increase CONSENT_VERSION.
    """
    lab.plan()
    lab.context("secret-notes.txt", NOTES)
    lab.ref = lab.ready(name="secret-data.csv")
    lab.prepare(lab.ref)
    found = [finding["id"] for finding in lab.finished(lab.ref)["findings"]]
    lab.explained(found)
    [body], [sent] = claude.bodies, claude.sent
    assert set(body) == {
        "model", "max_tokens", "system", "messages", "output_config", "fallbacks",
    }  # fmt: skip
    assert body["system"] == findings_module.RUN_INSTRUCTIONS
    assert [message["role"] for message in body["messages"]] == ["user"]

    def keys(items):
        return {key for item in items for key in item}

    assert set(sent) == {
        "study", "verified_methodology", "background_research", "issues", "incomplete",
    }  # fmt: skip
    # Only ever our own names of the parts that were shortened.
    assert sent["incomplete"] == []
    assert set(sent["study"]) == {"project", "experiment"}
    assert keys(sent["verified_methodology"]) == {"id", "kind", "statement", "source"}
    assert keys(sent["background_research"]) == {"id", "source", "text"}
    assert keys(sent["issues"]) == {
        "issue_id", "check", "severity", "found_by", "title", "description", "rule",
        "requirement_id", "column", "variable", "row_count", "rows", "evidence",
        "background_research",
    }  # fmt: skip
    everything = json.dumps(body)
    for private in ("secret-", "plan.txt", "alice", str(lab.env.project_id)):
        assert private not in everything


def test_values_from_cells_are_sent_so_the_text_must_say_it(lab, claude):
    lab.plan()
    lab.ref = lab.ready(
        b"plot,rate,grain yield,moisture,person\n"
        + b"".join(
            b"%d,1,4.%d,1%d,%s\n" % (n, n, n, b"zoe quartz" if n == 5 else b"Zoe Quartz")
            for n in range(1, 9)
        )
    )
    lab.explained([f["id"] for f in lab.finished(lab.ref)["findings"]])
    assert "Zoe Quartz" in json.dumps(claude.sent)


def test_logs_only_have_ids(lab, claude, ids, caplog):
    with caplog.at_level(logging.INFO):
        lab.withdraw()
        lab.agree()
        lab.explained(ids)
    assert "AI consent withdrawn user=alice" in caplog.text
    assert "AI consent given user=alice version=1" in caplog.text
    for private in ("Plants", "Field trial", "Moisture", "k-test"):
        assert private not in caplog.text
