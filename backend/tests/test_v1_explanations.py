"""Explanations of findings under /api/v1. The SDK is real, the Claude API simulated."""

import json
import uuid
from types import SimpleNamespace

import anthropic
import httpx2 as httpx
import pytest
from conftest import agree
from sqlalchemy import update
from test_explanations import explain_issue
from test_v1_datasets import at_once
from test_v1_documents import BOB, TIME
from test_v1_validation import TRIAL, Runs

from app.database.models import (
    ExplanationRequest,
    FindingExplanation,
    Job,
    JobStatus,
    utc_now,
)
from app.explanation.client import ClaudeClient

REFUSED = "Claude's explanation did not pass the reliability checks"
NOTES = (
    b"Results\nMoisture above twenty percent was seen after rain.\n\n"
    b"Discussion\nThe birds were quiet.\n"
)


class Explaining(Runs):
    def url(self, run="VR-0001"):
        return f"{self.project}/validation-runs/{run}/explanations"

    def explanations(self, status=200, **options):
        return self.call("GET", self.url(), status, **options)

    def generate(self, ids, status=202, **options):
        body = {"findingIds": list(ids)}
        return self.call("POST", self.url(), status, json=body, **options)

    def feedback(
        self, explanation_id, rating="helpful", note="", status=200, **options
    ):
        url = f"{self.project}/explanations/{explanation_id}/feedback"
        body = {"rating": rating, "note": note}
        return self.call("PUT", url, status, json=body, **options)

    def explained(self, ids):
        self.generate(ids)
        self.work()
        return self.explanations()


@pytest.fixture
def lab(env):
    return Explaining(env)


@pytest.fixture
def claude(lab):
    """A simulated Claude API. Replace ``respond`` or ``write`` to change it."""
    agree(lab.env.client)

    def write(content):
        return [explain_issue(issue) for issue in content["issues"]]

    def respond(content):
        return message(json.dumps({"explanations": state.write(content)}))

    def message(text, stop_reason="end_turn"):
        return httpx.Response(200, json={
            "id": "msg_1", "type": "message", "role": "assistant",
            "model": "claude-opus-5-6", "content": [{"type": "text", "text": text}],
            "stop_reason": stop_reason, "stop_sequence": None,
            "usage": {"input_tokens": 1, "output_tokens": 1},
        })  # fmt: skip

    def handle(request):
        body = json.loads(request.content)
        state.bodies.append(body)
        state.sent.append(json.loads(body["messages"][0]["content"]))
        return state.respond(state.sent[-1])

    state = SimpleNamespace(
        bodies=[], sent=[], write=write, respond=respond, message=message
    )
    key = SimpleNamespace(get_secret_value=lambda: "k-test")
    settings = lab.env.settings.model_copy(update={"anthropic_api_key": key})
    simulated = ClaudeClient(
        settings, anthropic.DefaultHttpxClient(transport=httpx.MockTransport(handle))
    )
    # The background job already holds the app's own client.
    lab.env.app.state.claude._client = simulated._client.with_options(max_retries=0)
    return state


@pytest.fixture
def ids(lab):
    """The findings of a completed run: 3 errors and 2 met requirements."""
    lab.plan()
    lab.ref = lab.ready()
    return [finding["id"] for finding in lab.finished(lab.ref)["findings"]]


def states(view):
    return [item["status"] for item in view["explanations"]]


def test_from_the_request_to_the_explanation(lab, claude, ids):
    results = lab.run("VR-0001", "/results")
    before = lab.explanations()
    assert before == results | {
        "explanations": [
            {"findingId": i, "status": "not_generated", "failureReason": None, "versions": []}
            for i in ids
        ]
    }  # fmt: skip

    queued = lab.generate(ids[:2])
    assert states(queued) == ["generating"] * 2 + ["not_generated"] * 3
    assert claude.bodies == []  # the answer does not wait for Claude
    assert queued.pop("leftOut") == 0
    assert lab.explanations() == queued
    assert lab.activity()[0] == ("explanations_requested", "VR-0001")

    lab.work()
    after = lab.explanations()
    assert states(after) == ["completed"] * 2 + ["not_generated"] * 3
    first = after["explanations"][0]
    [version] = first["versions"]
    assert TIME.fullmatch(version["generatedAt"])
    assert first == {
        "findingId": ids[0], "status": "completed", "failureReason": None,
        "versions": [{
            "id": version["id"], "findingId": ids[0], "version": 1,
            "generatedAt": version["generatedAt"], "generatedBy": "claude-opus-5-6",
            "detected": "The check found something to review.",
            "significance": "It may affect the comparison.",
            "causes": ["A record may be missing."],
            "investigations": ["Check the original records."],
            "limitations": [
                "This rests on the finding and its recorded evidence, not on the full "
                "dataset.",
                "No Research Set was prepared for this dataset version, so your "
                "research context could not be used.",
            ],
            "passages": [], "sufficientEvidence": False, "feedback": None,
        }],
    }  # fmt: skip
    # The findings are still those of M6, word for word.
    assert {key: after[key] for key in results} == results
    assert lab.run("VR-0001", "/results") == results


def test_only_the_researcher_starts_a_request(lab, claude, ids):
    lab.explanations()
    lab.work()
    assert claude.bodies == []
    assert lab.count(ExplanationRequest) == 0


def test_what_claude_is_told(lab, claude, ids):
    lab.explained(ids)
    [body], [sent] = claude.bodies, claude.sent
    assert body["model"] == "claude-opus-5-6"
    assert "severity" not in json.dumps(body["output_config"]["format"]["schema"])
    assert sent["study"] == {"project": "Plants", "experiment": "Field trial"}
    assert [r["statement"] for r in sent["verified_methodology"]] == [
        "Plot, rate, grain yield and moisture", "4 plots", "Moisture between 10% and 20%",
    ]  # fmt: skip
    issue = sent["issues"][4]
    assert (issue["issue_id"], issue["severity"]) == (ids[4], "error")
    assert (issue["variable"], issue["rows"], issue["row_count"]) == (
        "Moisture",
        [4],
        1,
    )
    assert issue["requirement_id"] == "R3"
    # Not the dataset, file names or people.
    everything = json.dumps(sent)
    for private in ("4.3", "14.2", "plan.txt", "Trial.csv", "alice"):
        assert private not in everything


def test_related_research_is_supplied_and_kept(lab, claude, ids):
    lab.context("notes.txt", NOTES)
    lab.prepare(lab.ref)
    results = lab.finished(lab.ref, "methodology", ["sample_size", "expected_ranges"])
    size, moist = [finding["id"] for finding in results["findings"]]
    claude.write = lambda content: [
        explain_issue(issue, source_ids=issue["background_research"])
        for issue in content["issues"]
    ]
    lab.url = lambda run="VR-0002": Explaining.url(lab, run)
    without, related = lab.explained([size, moist])["explanations"]

    [sent] = claude.sent
    [excerpt] = sent["background_research"]
    assert "after rain" in excerpt["text"]
    assert [i["background_research"] for i in sent["issues"]] == [[], [excerpt["id"]]]
    assert "notes.txt" not in json.dumps(sent)
    [version] = related["versions"]
    [passage] = version["passages"]
    assert (passage["filename"], passage["matchedTerms"]) == ("notes.txt", ["moisture"])
    assert version["sufficientEvidence"] is True
    assert version["limitations"][1].startswith("1 passage gives background")
    assert without["versions"][0]["sufficientEvidence"] is False
    assert "No passage in the Research Set" in without["versions"][0]["limitations"][1]

    # Kept as it was, also if the document is deleted later.
    lab.on({"id": passage["documentId"]}, "DELETE", status=204)
    assert lab.explanations()["explanations"][1] == related


def test_regenerating_adds_a_version(lab, claude, ids):
    first = lab.explained(ids[:1])["explanations"][0]["versions"]
    claude.write = lambda content: [
        explain_issue(
            i, explanation="Another view.", possible_causes=[], uncertainty="?"
        )
        for i in content["issues"]
    ]
    queued = lab.generate(ids[:1])["explanations"][0]
    assert (queued["status"], queued["versions"]) == ("generating", first)
    lab.work()
    newer, older = lab.explanations()["explanations"][0]["versions"]
    assert [older] == first
    assert (newer["version"], newer["detected"]) == (2, "Another view.")
    assert newer["causes"] == [
        "The recorded information does not point to a particular cause."
    ]
    assert newer["limitations"][-1] == "?"


@pytest.mark.parametrize(
    "changes",
    [
        {"explanation": "The mean is 77.7."},
        {"implications": "See Smith et al."},
        {"recommendations": []},
        {"explanation": "We removed the row."},
        {"source_ids": ["B9"]},
        # Belongs to another finding of the same request.
        {"explanation": "The value is 31.5."},
        {"issue_id": "VR-0009-F01"},
    ],
)
def test_an_unreliable_answer_is_refused_for_that_finding_only(
    lab, claude, ids, changes
):
    claude.write = lambda content: [
        explain_issue(i, **(changes if i["issue_id"] == ids[0] else {}))
        for i in content["issues"]
    ]
    view = lab.explained(ids)
    assert states(view) == ["failed"] + ["completed"] * 4
    assert view["explanations"][0]["failureReason"].startswith(REFUSED)
    assert view["explanations"][0]["versions"] == []


def test_a_failure_leaves_everything_else_and_can_be_retried(lab, claude, ids):
    done = lab.explained(ids[:1])["explanations"][0]
    respond = claude.respond
    error = {"type": "error", "error": {"type": "x", "message": "secret detail"}}
    claude.respond = lambda _: httpx.Response(529, json=error)
    view = lab.explained(ids[:2])
    reason = "Claude could not be reached. Try again later."
    assert view["explanations"][0] == done | {
        "status": "failed",
        "failureReason": reason,
    }
    assert view["explanations"][1]["failureReason"] == reason
    assert view["run"]["status"] == "completed"

    claude.respond = respond
    view = lab.explained(ids[:2])
    assert states(view)[:2] == ["completed"] * 2
    assert view["explanations"][0]["failureReason"] is None
    assert [len(e["versions"]) for e in view["explanations"][:2]] == [2, 1]


@pytest.mark.parametrize(
    "stop, reason",
    [
        ("refusal", "Claude declined to explain these issues."),
        ("max_tokens", "Claude did not finish its answer. Try again."),
    ],
)
def test_an_answer_without_a_normal_end_is_not_used(lab, claude, ids, stop, reason):
    text = json.dumps({"explanations": [explain_issue({"issue_id": ids[0]})]})
    claude.respond = lambda _: claude.message(text, stop)
    assert lab.explained(ids[:1])["explanations"][0]["failureReason"] == reason


def many(lab):
    """A run with 12 findings."""
    header = ",".join(f"m{n}_cm" for n in range(12))
    content = f"plot,{header}\nP1{',' * 12}\nP2{',1' * 12}\n"
    ref = lab.dataset(content.encode())
    findings = lab.finished(ref, "general", ["missing_data"])["findings"]
    assert len(findings) == 12
    return [finding["id"] for finding in findings]


def test_finished_groups_are_saved_and_an_outage_stops_the_rest(lab, claude):
    ids = many(lab)
    respond, seen = claude.respond, []

    def fail_second(content):
        seen.append(states(lab.explanations()))
        return httpx.Response(429, json={}) if len(seen) == 2 else respond(content)

    claude.respond = fail_second
    view = lab.explained(ids)
    assert seen[1] == ["completed"] * 5 + ["generating"] * 7
    assert states(view) == ["completed"] * 5 + ["failed"] * 7
    assert len(claude.bodies) == 2  # the third group was not tried


def test_an_interrupted_request_continues_with_the_next_group(lab, claude):
    ids = many(lab)
    respond = claude.respond

    class Stopped(BaseException):
        """As if the server had stopped."""

    def stop(content):
        if len(claude.bodies) == 2:
            raise Stopped
        return respond(content)

    claude.respond = stop
    lab.generate(ids)
    with pytest.raises(Stopped):
        lab.work()
    with lab.sessions() as session:
        session.execute(
            update(Job)
            .where(Job.status == JobStatus.RUNNING)
            .values(lease_expires_at=utc_now().replace(year=2000))
        )
        session.commit()
    lab.work()
    # Claude may have got the second group, so it is not sent again.
    found = states(lab.explanations())
    assert found == ["completed"] * 5 + ["failed"] * 5 + ["completed"] * 2
    assert lab.count(FindingExplanation) == 7
    assert [len(sent["issues"]) for sent in claude.sent] == [5, 5, 2]


def test_nobody_pays_twice_for_simultaneous_requests(lab, claude, ids):
    message = "These explanations are already being generated."
    body = {"findingIds": ids[:2]}
    url = f"/api/v1{lab.url()}"
    for _ in range(2):  # the first explanation, and then a new version
        responses = at_once(4, lambda: lab.env.client.post(url, json=body))
        assert sorted(r.status_code for r in responses) == [202, 409, 409, 409]
        error = lab.generate(ids[1:3], 409)
        assert error == {"code": "invalid", "message": message}
        assert states(lab.explanations())[2] == "not_generated"  # all or nothing
        lab.work()
    assert len(claude.bodies) == 2


def test_requests_that_make_no_sense(lab, claude, ids):
    message = "Choose at least one finding to explain."
    for wanted in ([], ["VR-0002-F01", "x"]):
        assert lab.generate(wanted, 422)["message"] == message
    lab.start(lab.ref)  # has no findings yet
    body = {"findingIds": ["VR-0002-F01"]}
    error = lab.call("POST", lab.url("VR-0002"), 422, json=body)
    assert error["message"] == message
    assert lab.count(ExplanationRequest) == 0


def test_without_a_key_nothing_is_sent(lab, ids):
    error = lab.generate(ids, 409)
    assert error["code"] == "invalid"
    assert error["message"].startswith("Explanations are not set up on this server.")
    assert states(lab.explanations()) == ["not_generated"] * 5


def test_a_key_that_is_removed_before_the_work_begins(lab, claude, ids):
    lab.generate(ids[:1])
    lab.env.app.state.claude._client = None
    lab.work()
    [first, *_] = lab.explanations()["explanations"]
    assert first["status"] == "failed"
    assert first["failureReason"].startswith("Explanations are not set up")


def test_feedback_belongs_to_one_version(lab, claude, ids):
    lab.explained(ids[:1])
    view = lab.explained(ids[:1])
    newer, older = view["explanations"][0]["versions"]
    changed = lab.feedback(older["id"], "investigate", "  Ask the lab. ")
    given = changed["explanations"][0]["versions"][1]["feedback"]
    assert TIME.fullmatch(given["givenAt"])
    assert given == {
        "rating": "investigate", "note": "Ask the lab.", "givenAt": given["givenAt"],
    }  # fmt: skip
    # Nothing else is different.
    changed["explanations"][0]["versions"][1]["feedback"] = None
    assert changed == view

    lab.feedback(older["id"], "helpful")
    kept, replaced = lab.explanations()["explanations"][0]["versions"]
    assert kept == newer
    assert (replaced["feedback"]["rating"], replaced["feedback"]["note"]) == (
        "helpful",
        "",
    )
    assert lab.feedback(older["id"], "great", status=422)["code"] == "invalid"
    assert lab.feedback(older["id"], note="x" * 1001, status=422)["code"] == "invalid"


def test_explanations_are_private_to_their_project(lab, claude, ids):
    view = lab.explained(ids[:1])
    explanation = view["explanations"][0]["versions"][0]["id"]
    lab.explanations(404, headers=BOB)
    lab.generate(ids, 404, headers=BOB)
    lab.feedback(explanation, status=404, headers=BOB)

    body = {"name": "Other", "description": "", "category": "Other", "status": "active"}
    other = lab.call("POST", "/projects", 201, json=body)["id"]
    own, lab.project = lab.project, f"/projects/{other}"
    assert lab.explanations(404)["message"] == "This validation run does not exist."
    lab.generate(ids, 404)
    missing = "This explanation does not exist."
    assert lab.feedback(explanation, status=404)["message"] == missing
    lab.project = own
    assert lab.feedback(uuid.uuid4(), status=404)["message"] == missing
    lab.feedback("x", status=404)
    assert lab.explanations() == view


def test_logs_do_not_reveal_content(lab, claude, ids, caplog):
    caplog.set_level("DEBUG", "app")
    claude.write = lambda content: [
        explain_issue(i, explanation="Secret 77.7") for i in content["issues"]
    ]
    lab.explained(ids)
    assert "unknown_number" in caplog.text
    for secret in (
        "Secret",
        "77.7",
        "Moisture",
        "Plants",
        "k-test",
        TRIAL[:10].decode(),
    ):
        assert secret not in caplog.text
