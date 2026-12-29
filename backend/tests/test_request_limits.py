"""How many requirements a document can have, and how much is sent to Claude at once."""

import json

import pytest
from sqlalchemy import func, select
from test_explanations import explain_issue
from test_v1_consent import Consenting
from test_v1_datasets import at_once
from test_v1_explanations import claude, many, states  # noqa: F401
from test_v1_reports import Reporting, section, text_of

from app.database.models import (
    Document,
    DocumentCategory,
    DocumentRequirement,
    RequirementDecision,
    RequirementType,
)
from app.documents.service import MAX_CONFIRMED_REQUIREMENTS
from app.explanation import client as client_module
from app.explanation import request_size
from app.explanation.client import ClaudeError
from app.explanation.consent import Consent
from app.explanation.prompt import RUN_INSTRUCTIONS
from app.explanation.request_size import MAX_REQUEST_CHARACTERS

# ruff: noqa: F811  (fixtures are used by name)

CONFIRMED, PENDING = RequirementDecision.CONFIRMED, RequirementDecision.PENDING
FULL = "A document can have up to 200 confirmed requirements. Reject one first."
TOO_LONG = (
    "There is too much information about this to send to Claude, so nothing was sent."
)


class Limits(Reporting, Consenting):
    def grow(self, count, statement="24 plants", decision=CONFIRMED):
        """Add requirements without the limit, as before there was one."""
        with self.sessions() as session:
            document_id = session.scalar(
                select(Document.id).where(
                    Document.category == DocumentCategory.METHODOLOGY
                )
            )
            last = session.scalar(
                select(func.max(DocumentRequirement.position)).where(
                    DocumentRequirement.document_id == document_id
                )
            )
            for number in range((last or 0) + 1, (last or 0) + count + 1):
                session.add(
                    DocumentRequirement(
                        document_id=document_id,
                        position=number,
                        kind=RequirementType.GROUPS_CONDITIONS,
                        statement=statement.replace("#", str(number)),
                        source="Page 1, Methods",
                        decision=decision,
                    )
                )
            session.commit()

    def open_document(self, confirmed):
        document = self.processed(content=b"Plants are green.")
        self.grow(confirmed)
        return self.on(document)

    def limitations(self):
        return [
            item["versions"][0]["limitations"]
            for item in self.explanations()["explanations"]
            if item["versions"]
        ]


@pytest.fixture
def lab(env):
    return Limits(env)


@pytest.fixture
def limit(monkeypatch):
    def change(characters):
        for module in (request_size, client_module):
            monkeypatch.setattr(module, "MAX_REQUEST_CHARACTERS", characters)

    return change


def length(body):
    return len(body["system"]) + len(body["messages"][0]["content"])


def confirmed_in(document):
    return [r["decision"] for r in document["requirements"]].count("confirmed")


# Requirements of one document


def test_the_limit_is_the_approved_one():
    assert (MAX_CONFIRMED_REQUIREMENTS, MAX_REQUEST_CHARACTERS) == (200, 60_000)


def test_the_200th_can_be_added_and_the_next_one_not(lab):
    document = lab.open_document(199)
    assert confirmed_in(lab.add(document)) == 200
    assert lab.add(document, status=409) == {"code": "invalid", "message": FULL}
    assert len(lab.on(document)["requirements"]) == 200
    assert lab.on(document, "POST", "/verify")["verified"] is True


def test_the_200th_can_be_confirmed_and_the_next_one_not(lab):
    document = lab.open_document(199)
    lab.grow(2, decision=PENDING)
    one, two = lab.on(document)["requirements"][-2:]
    assert confirmed_in(lab.decide(document, one, "confirmed")) == 200
    error = lab.decide(document, two, "confirmed", 409)
    assert error == {"code": "invalid", "message": FULL}
    # Saying it again adds nothing, and everything else still works.
    lab.decide(document, one, "confirmed")
    lab.decide(document, two, "rejected")
    lab.decide(document, one, "rejected")
    assert confirmed_in(lab.decide(document, two, "confirmed")) == 200


def test_suggestions_and_rejected_ones_do_not_count(lab):
    document = lab.open_document(1)
    lab.grow(250, decision=PENDING)
    lab.grow(250, decision=RequirementDecision.REJECTED)
    assert confirmed_in(lab.add(document)) == 2


def test_each_document_has_its_own_limit(lab):
    lab.open_document(200)
    other = lab.processed("other.txt", b"Plants are green.")
    lab.add(other)


def test_too_many_from_before_the_limit_cannot_be_verified(lab):
    document = lab.open_document(203)
    error = lab.on(document, "POST", "/verify", 409)
    assert error["message"] == FULL.replace("Reject one", "Reject 3")
    for requirement in lab.on(document)["requirements"][:3]:
        lab.decide(document, requirement, "rejected")
    assert lab.on(document, "POST", "/verify")["verified"] is True


def test_simultaneous_additions_do_not_pass_the_limit(lab):
    document = lab.open_document(197)
    url = f"/api/v1{lab.project}/documents/{document['id']}/requirements"
    body = {"kind": "sample_size", "statement": "24 plants"}
    answers = at_once(8, lambda: lab.env.client.post(url, json=body).status_code)
    assert sorted(answers) == [201] * 3 + [409] * 5
    assert confirmed_in(lab.on(document)) == 200


# What fits into one request


@pytest.fixture
def run(lab, claude):
    """Five findings: three cite one of the first requirements."""
    lab.plan()
    lab.ref = lab.ready()
    return [finding["id"] for finding in lab.finished(lab.ref)["findings"]]


def test_a_short_request_is_complete(lab, claude, run):
    lab.explained(run)
    [sent] = claude.sent
    assert sent["incomplete"] == []
    assert len(sent["verified_methodology"]) == 3
    assert [len(items) for items in lab.limitations()] == [2] * 5
    assert "- incomplete: " in claude.bodies[0]["system"]


@pytest.mark.parametrize(
    "statement",
    ["Rule # " + "x" * 290, "Règle # " + "é" * 280, 'Say "#"\n' * 30, "🌱# " * 90],
    ids=["plain", "accents", "quotes and lines", "emoji"],
)
def test_long_requirements_fill_the_request_but_not_more(lab, claude, run, statement):
    lab.grow(400, statement)
    lab.explained(run)
    [body], [sent] = claude.bodies, claude.sent
    methodology = sent["verified_methodology"]
    one_more = len(json.dumps(methodology[-1], ensure_ascii=False)) + 10
    assert MAX_REQUEST_CHARACTERS - one_more < length(body) <= MAX_REQUEST_CHARACTERS

    # The first ones in the order of the document, and none twice.
    ids = [requirement["id"] for requirement in methodology]
    assert ids == [f"R{number}" for number in range(1, len(ids) + 1)]
    assert sent["incomplete"] == ["verified_methodology"]
    assert states(lab.explanations()) == ["completed"] * 5
    note = (
        f"{403 - len(ids)} of 403 confirmed requirements were not sent to Claude, "
        "because the request would have been too long."
    )
    assert [items[2:] for items in lab.limitations()] == [[note]] * 5


def test_cited_requirements_go_before_all_others(lab, claude):
    document = lab.processed("plan.txt", b"Wheat grows.")
    lab.add(document, "required_variables", "Plot, rate, grain yield and moisture")
    lab.grow(198, "Rule # " + "x" * 290)
    lab.add(document, "sample_size", "4 plots")
    lab.on(document, "POST", "/verify")
    ref = lab.ready()
    [finding] = lab.finished(ref, "methodology", ["sample_size"])["findings"]
    lab.explained([finding["id"]])
    [sent] = claude.sent
    assert sent["issues"][0]["requirement_id"] == "R200"
    ids = [requirement["id"] for requirement in sent["verified_methodology"]]
    assert ids == [f"R{number}" for number in range(1, len(ids))] + ["R200"]
    assert 100 < len(ids) < 200
    assert length(claude.bodies[0]) <= MAX_REQUEST_CHARACTERS


def passages(lab, count):
    """The first ones are about both columns, and so more relevant."""
    text = "".join(
        f"{'Moisture and grain yield' if n < 3 else 'Moisture'} {n} {'rain ' * 390}\n\n"
        for n in range(count)
    )
    lab.context("notes.txt", text.encode())
    lab.prepare(lab.ref)
    results = lab.finished(lab.ref, "both", ["missing_data", "expected_ranges"])
    lab.url = lambda run="VR-0002": Limits.url(lab, run)
    return [finding["id"] for finding in results["findings"]]


def test_passages_go_before_requirements_that_nothing_cites(lab, claude, run):
    found = passages(lab, 20)
    lab.grow(200, "Rule # " + "x" * 290)
    lab.explained(found)
    [body], [sent] = claude.bodies, claude.sent
    assert len(sent["background_research"]) == 20
    assert 0 < len(sent["verified_methodology"]) < 100
    assert sent["incomplete"] == ["verified_methodology"]
    assert length(body) <= MAX_REQUEST_CHARACTERS


def test_every_finding_keeps_its_best_passages(lab, claude, run, limit):
    found = passages(lab, 12)
    limit(len(RUN_INSTRUCTIONS) + 2_000 + 5 * 2_100)
    claude.write = lambda content: [
        explain_issue(issue, source_ids=issue["background_research"])
        for issue in content["issues"]
    ]
    lab.explained(found)
    [body], [sent] = claude.bodies, claude.sent
    assert length(body) <= len(RUN_INSTRUCTIONS) + 2_000 + 5 * 2_100
    kept = {passage["id"] for passage in sent["background_research"]}
    assert 3 <= len(kept) < 12 and {"B1", "B2", "B3"} <= kept
    assert "background_research" in sent["incomplete"]
    assert all(issue["background_research"] for issue in sent["issues"])
    for issue in sent["issues"]:
        assert set(issue["background_research"]) <= kept

    explained = [e for e in lab.explanations()["explanations"] if e["versions"]]
    assert len(explained) == len(found)
    for item, issue in zip(explained, sent["issues"], strict=True):
        [version] = item["versions"]
        # Only what Claude got is shown as evidence.
        count = len(version["passages"])
        assert count == len(issue["background_research"])
        assert version["limitations"][1].startswith(f"{count} passage")
    # All twelve are about moisture, and all three about grain yield were sent.
    first, last = explained[0]["versions"][0], explained[-1]["versions"][0]
    assert len(first["passages"]) == 3 and len(first["limitations"]) == 2
    assert last["limitations"][2] == (
        f"{12 - len(last['passages'])} of 12 related passages were not sent to Claude, "
        "because the request would have been too long."
    )


def test_a_finding_without_space_for_research_says_so(lab, claude, run, limit):
    found = passages(lab, 4)
    lab.explained(found[-1:])
    without = {**claude.sent[0], "background_research": [], "verified_methodology": []}
    limit(len(RUN_INSTRUCTIONS) + len(json.dumps(without)) + 700)
    lab.explained(found[-1:])
    assert claude.sent[1]["background_research"] == []
    assert length(claude.bodies[1]) < length(claude.bodies[0])
    [version] = [
        e["versions"][0] for e in lab.explanations()["explanations"] if e["versions"]
    ]
    assert version["passages"] == [] and version["sufficientEvidence"] is False
    assert version["limitations"][1:3] == [
        "Your research context could not be used for this finding.",
        "4 of 4 related passages were not sent to Claude, because the request would "
        "have been too long.",
    ]
    assert "No passage in the Research Set" not in str(version)


@pytest.mark.parametrize(
    "change",
    [{"source_ids": ["R403"]}, {"explanation": "The rule asks for 7391 plots."}],
    ids=["source", "number"],
)
def test_what_was_left_out_cannot_be_used_in_an_answer(lab, claude, run, change):
    lab.grow(399, "Rule # " + "x" * 290)
    lab.grow(1, "7391 plots")
    with lab.sessions() as session:  # longer than the last bit of space
        last = session.scalars(
            select(DocumentRequirement).order_by(DocumentRequirement.position.desc())
        ).first()
        last.statement += " " + "y" * 600
        session.commit()
    claude.write = lambda content: [
        explain_issue(issue, **change) for issue in content["issues"]
    ]
    lab.explained(run)
    assert "7391" not in json.dumps(claude.sent)
    assert states(lab.explanations()) == ["failed"] * 5


def test_the_note_reaches_the_report(lab, claude, run):
    lab.grow(400, "Rule # " + "x" * 290)
    lab.explained(run)
    note = lab.limitations()[0][2]
    report = lab.written("explanations")
    assert note in section(report, "Evidence and limitations")["items"]
    assert note in text_of(lab.pdf().content)


def test_older_explanations_keep_their_text(lab, claude, run):
    lab.explained(run[:1])
    before = lab.explanations()["explanations"][0]["versions"]
    lab.grow(400, "Rule # " + "x" * 290)
    after = lab.explained(run[:1])["explanations"][0]["versions"]
    assert after[1:] == before
    assert len(after[0]["limitations"]) == len(before[0]["limitations"]) + 1


# The last check before sending


def asked(lab, instructions, content):
    claude = lab.env.app.state.claude
    return claude.ask(instructions, content, consent=Consent("alice"))


def test_exactly_the_maximum_is_sent_and_one_more_is_not(lab, claude):
    claude.respond = lambda content: claude.message('{"explanations": []}')
    room = MAX_REQUEST_CHARACTERS - len(RUN_INSTRUCTIONS)
    asked(lab, RUN_INSTRUCTIONS, json.dumps("é" * (room - 2), ensure_ascii=False))
    assert length(claude.bodies[0]) == MAX_REQUEST_CHARACTERS
    with pytest.raises(ClaudeError) as caught:
        asked(lab, RUN_INSTRUCTIONS, json.dumps("é" * (room - 1), ensure_ascii=False))
    assert caught.value.code == "claude_request_too_long"
    assert len(claude.bodies) == 1


def test_a_request_that_is_still_too_long_costs_nothing(
    lab, claude, monkeypatch, caplog
):
    """It is not sent, its findings are returned, and the next group goes on."""
    found = many(lab)
    lab.generate(found)
    monkeypatch.setattr(client_module, "MAX_REQUEST_CHARACTERS", 100)
    lab.worker.run_next()
    assert claude.bodies == []
    monkeypatch.undo()
    lab.work()
    assert [[i["issue_id"] for i in sent["issues"]] for sent in claude.sent] == [
        found[5:10], found[10:],
    ]  # fmt: skip
    assert states(lab.explanations()) == ["failed"] * 5 + ["completed"] * 7
    assert lab.reasons()[:5] == [TOO_LONG] * 5
    assert sum(lab.used()) == 7
    assert "too long characters=" in caplog.text and "Plants" not in caplog.text

    lab.explained(found[:5])  # and they can be tried again
    assert states(lab.explanations()) == ["completed"] * 12
    assert sum(lab.used()) == 12
