"""Explanations by Claude. The real SDK is used, with a simulated API behind it."""

import json
import logging
import uuid
from datetime import timedelta
from types import SimpleNamespace

import anthropic
import httpx2 as httpx
import pytest
from conftest import agree
from sqlalchemy import update
from test_mapping import assert_error, lab  # noqa: F401  (lab is a fixture)
from test_validation import (  # noqa: F401  (check is a fixture)
    COLUMNS,
    GOOD,
    HEIGHT,
    check,
)

from app.database.models import ExplanationStatus, IssueExplanation, utc_now
from app.explanation import client as client_module
from app.explanation import consent as consent_module
from app.explanation import context as context_module
from app.explanation import request_size
from app.explanation import service as service_module
from app.explanation.checks import ExplanationText, find_problem
from app.explanation.client import ClaudeClient
from app.explanation.consent import CONSENT_VERSION

# ruff: noqa: F811  (fixtures are used by name)

SIZE = ("sample_size", {"count": 9})
BAD = GOOD + "P3,Control,2026-01-01,x\n"


def explain_issue(issue, **changes):
    return {
        "issue_id": issue["issue_id"],
        "explanation": "The check found something to review.",
        "implications": "It may affect the comparison.",
        "possible_causes": ["A record may be missing."],
        "recommendations": ["Check the original records."],
        "uncertainty": None,
        "source_ids": [],
    } | changes


@pytest.fixture
def claude(lab):
    """A simulated Claude API. Replace ``respond`` or ``write`` to change it."""
    agree(lab.env.client)

    def write(content):
        return [explain_issue(issue) for issue in content["issues"]]

    def respond(content):
        text = json.dumps({"explanations": state.write(content)})
        return message([{"type": "text", "text": text}])

    def message(content, stop_reason="end_turn", model="claude-opus-5-6"):
        return httpx.Response(200, json={
            "id": "msg_1", "type": "message", "role": "assistant", "model": model,
            "content": content, "stop_reason": stop_reason, "stop_sequence": None,
            "usage": {"input_tokens": 1, "output_tokens": 1},
        })  # fmt: skip

    def handle(request):
        body = json.loads(request.content)
        state.requests.append(request)
        state.bodies.append(body)
        state.sent.append(json.loads(body["messages"][0]["content"]))
        return state.respond(state.sent[-1])

    state = SimpleNamespace(
        requests=[], bodies=[], sent=[], write=write, respond=respond, message=message
    )
    settings = lab.env.settings.model_copy(
        update={"anthropic_api_key": SimpleNamespace(get_secret_value=lambda: "k-test")}
    )
    lab.env.app.state.claude = ClaudeClient(
        settings, anthropic.DefaultHttpxClient(transport=httpx.MockTransport(handle))
    )
    lab.env.app.state.claude._client = lab.env.app.state.claude._client.with_options(
        max_retries=0
    )
    return state


@pytest.fixture
def explain(lab):
    def post(run_id):
        url = f"{lab.base}/validation-runs/{run_id}/explain"
        response = lab.client.post(url, params={"limit": 200})
        assert response.status_code == 200, response.text
        return response.json()

    return post


@pytest.fixture
def saved(lab):
    def get(run_id, path="explanations"):
        url = f"{lab.base}/validation-runs/{run_id}/{path}"
        return lab.client.get(url, params={"limit": 200}).json()

    return get


def test_issues_come_from_python_and_text_from_claude(check, claude, explain, saved):
    check(BAD, HEIGHT, SIZE)
    run_id = check.run["id"]
    report = saved(run_id, "report")
    before = saved(run_id)
    assert before["totals"]["not_requested"] == before["total"] == report["total"] > 1

    body = explain(run_id)
    # Severity, evidence, rows and IDs are those of the report, word for word.
    assert [item["issue"] for item in body["issues"]] == report["issues"]
    assert body["totals"] == {
        "completed": report["total"], "failed": 0, "pending": 0, "not_requested": 0,
    }  # fmt: skip
    first = body["issues"][0]
    assert (first["status"], first["error"]) == ("completed", None)
    written = first["explanation"]
    assert written["recommendations"] == ["Check the original records."]
    assert (written["model"], written["requested_by"]) == ("claude-opus-5-6", "alice")
    assert saved(run_id) == body
    assert saved(run_id, "report") == report

    explain(run_id)  # nothing is left, so nothing is paid for
    assert len(claude.requests) == 1


def test_request_to_claude(check, claude, explain, lab):
    check(BAD, HEIGHT, SIZE)
    explain(check.run["id"])
    [body], [sent] = claude.bodies, claude.sent
    assert body["model"] == "claude-opus-5-6"
    assert body["fallbacks"] == "default"
    assert claude.requests[0].headers["anthropic-beta"]
    schema = json.dumps(body["output_config"]["format"]["schema"])
    assert "severity" not in schema

    assert sent["study"] == {"project": "Plants", "experiment": "S"}
    [size] = [r for r in sent["verified_methodology"] if r["kind"] == "sample_size"]
    assert size["value"]["count"] == 9
    issues = {issue["type"]: issue for issue in sent["issues"]}
    assert issues["sample_size_mismatch"]["requirement_id"] == size["id"]
    assert issues["invalid_number"]["examples"] == [{"row": 6, "value": "x"}]
    # Not the dataset, file names or people.
    everything = json.dumps(sent)
    for private in ("P2", "plants.csv", "alice", "2026-01-02"):
        assert private not in everything


def test_long_findings_are_shortened(check, claude, explain):
    rows = "".join(f"P{i},Control,2026-01-01,x\n" for i in range(50))
    numbers = "".join(f"Q{i},Control,2026-01-01,{i % 9}\n" for i in range(80))
    check(GOOD + rows + numbers, HEIGHT)
    explain(check.run["id"])
    issues = {issue["type"]: issue for issue in claude.sent[0]["issues"]}
    found = issues["invalid_number"]
    assert (found["row_count"], len(found["rows"]), len(found["examples"])) == (50, 20, 20)


def test_research_is_relevant_and_labelled(check, claude, explain, lab, saved):
    check(BAD, HEIGHT)
    run_id, base = check.run["id"], lab.base
    mine = lab.client.get(f"{base}/experiments").json()["experiments"][0]["id"]
    other = lab.client.post(f"{base}/experiments", json={"name": "O"}).json()["id"]
    paper = (
        b"Introduction\nSoil was sampled weekly.\n\n"
        b"Methods\nPlant height was read with a ruler.\n"
    )
    file = lab.env.upload(("paper.txt", paper, "text/plain")).json()["accepted"][0]["id"]
    items = [
        {"title": "Heating", "content": "The heating failed.", "experiment_id": mine},
        {"title": "Elsewhere", "content": "Height of trees.", "experiment_id": other},
        {"title": "Paper", "file_id": file},
    ]
    for item in items:
        response = lab.client.post(f"{base}/research", json={"kind": "background", **item})
        assert response.status_code == 201, response.text

    def write(content):
        [used] = [r for r in content["background_research"] if r["title"] == "Paper"]
        return [explain_issue(i, source_ids=[used["id"]]) for i in content["issues"]]

    claude.write = write
    body = explain(run_id)
    research = claude.sent[0]["background_research"]
    # The passage about height comes first; the one about soil is left out.
    assert [(r["title"], r["section"]) for r in research] == [
        ("Paper", "Methods"), ("Heating", None),
    ]  # fmt: skip
    [source] = body["issues"][0]["explanation"]["sources"]
    assert (source["kind"], source["file_id"], source["file_name"]) == (
        "research", file, "paper.txt",
    )  # fmt: skip
    assert (source["title"], source["section"]) == ("Paper", "Methods")


@pytest.fixture
def limit(monkeypatch):
    def change(characters):
        for module in (request_size, client_module, context_module):
            monkeypatch.setattr(module, "MAX_REQUEST_CHARACTERS", characters)

    return change


def length(body):
    return len(body["system"]) + len(body["messages"][0]["content"])


def test_long_methodology_and_research_are_left_out_in_order(
    check, claude, explain, lab, limit
):
    groups = [("group", {"name": f"G{n} {'x' * 200}"}) for n in range(20)]
    check(BAD, *groups, HEIGHT, SIZE)
    run_id = check.run["id"]
    note = {"kind": "background", "title": "Note", "content": "Heating " * 200}
    assert lab.client.post(f"{lab.base}/research", json=note).status_code == 201
    claude.respond = lambda _: claude.message([], stop_reason="max_tokens")
    explain(run_id)
    [complete] = claude.sent
    assert complete["incomplete"] == []
    [size] = [r for r in complete["verified_methodology"] if r["kind"] == "sample_size"]
    cited = {issue["requirement_id"] for issue in complete["issues"]} - {None}
    assert size["id"] in cited

    most = length(claude.bodies[0]) - 1_000
    limit(most)
    explain(run_id)
    shorter = claude.sent[1]
    assert length(claude.bodies[1]) <= most
    assert shorter["issues"] == complete["issues"]
    assert shorter["background_research"] == complete["background_research"]
    assert cited <= {r["id"] for r in shorter["verified_methodology"]}
    assert shorter["incomplete"] == ["verified_methodology"]

    # A requirement that was left out can't be named as a source.
    [gone, *_] = [
        r["id"]
        for r in complete["verified_methodology"]
        if r not in shorter["verified_methodology"]
    ]
    claude.respond = lambda content: claude.message([{
        "type": "text",
        "text": json.dumps({"explanations": [
            explain_issue(issue, source_ids=[gone]) for issue in content["issues"]
        ]}),
    }])  # fmt: skip
    body = explain(run_id)
    assert body["totals"]["completed"] == 0


def test_fewer_issues_at_a_time_if_they_are_too_long(check, claude, explain, limit):
    check(BAD, HEIGHT, SIZE)
    run_id = check.run["id"]
    claude.respond = lambda _: claude.message([], stop_reason="max_tokens")
    explain(run_id)
    [all_issues] = [sent["issues"] for sent in claude.sent]
    alone = {**claude.sent[0], "verified_methodology": [], "issues": all_issues[:1]}
    limit(len(claude.bodies[0]["system"]) + len(json.dumps(alone)) + 250)
    explain(run_id)
    assert claude.sent[1]["issues"] == all_issues[:1]
    assert len(claude.sent) == 2

    limit(100)  # not even one fits
    body = explain(run_id)
    assert len(claude.sent) == 2
    assert body["issues"][0]["status"] == "failed"
    assert body["issues"][0]["error"]["code"] == "claude_request_too_long"


def test_methodology_is_the_one_the_run_used(check, claude, explain):
    check(BAD, HEIGHT, SIZE)
    check.activate(HEIGHT, ("sample_size", {"count": 77}))
    claude.write = lambda content: [
        explain_issue(i, source_ids=[i["requirement_id"]] if i["requirement_id"] else [])
        for i in content["issues"]
    ]
    body = explain(check.run["id"])
    # Compare the values themselves: searching the text for "77" also matches IDs.
    assert [
        requirement["value"]["count"]
        for content in claude.sent
        for requirement in content["verified_methodology"]
        if requirement["kind"] == "sample_size"
    ] == [9]
    for item in body["issues"]:
        requirement = item["issue"]["requirement"]
        used = [s["requirement_id"] for s in item["explanation"]["sources"]]
        assert used == ([requirement["id"]] if requirement else [])


def error(status):
    body = {"type": "error", "error": {"type": "x", "message": "secret detail"}}
    return lambda _content: httpx.Response(status, json=body)


def timeout(_content):
    raise httpx.ReadTimeout("secret detail")


def no_connection(_content):
    raise httpx.ConnectError("secret detail")


@pytest.mark.parametrize(
    "respond, code",
    [
        (error(400), "claude_request_rejected"),
        (error(401), "claude_request_rejected"),
        (error(429), "claude_rate_limited"),
        (error(500), "claude_unavailable"),
        (error(529), "claude_unavailable"),
        (timeout, "claude_timeout"),
        (no_connection, "claude_unavailable"),
    ],
)
def test_api_failures_leave_everything_else_available(
    check, claude, explain, saved, caplog, respond, code
):
    check(BAD, HEIGHT, SIZE)
    run_id = check.run["id"]
    report, issues = saved(run_id, "report"), saved(run_id, "issues")
    works, claude.respond = claude.respond, respond

    body = explain(run_id)
    assert {item["status"] for item in body["issues"]} == {"failed"}
    assert {item["error"]["code"] for item in body["issues"]} == {code}
    assert [item["issue"] for item in body["issues"]] == report["issues"]
    assert "secret" not in json.dumps(body) + caplog.text
    assert (saved(run_id, "report"), saved(run_id, "issues")) == (report, issues)

    claude.respond = works
    assert explain(run_id)["totals"]["completed"] == body["total"]


@pytest.mark.parametrize(
    "content, stop_reason, code",
    [
        ([], "refusal", "claude_declined"),
        ([{"type": "text", "text": '{"expl'}], "max_tokens", "claude_incomplete"),
        ([], "schema_enforcement_failed", "claude_incomplete"),
        ([{"type": "text", "text": "Hello"}], "end_turn", "claude_invalid_answer"),
        ([{"type": "text", "text": '{"a": 1}'}], "end_turn", "claude_invalid_answer"),
        ([], "end_turn", "claude_invalid_answer"),
    ],
)
def test_unusable_answers(check, claude, explain, content, stop_reason, code):
    check(BAD, HEIGHT)
    claude.respond = lambda _content: claude.message(content, stop_reason)
    body = explain(check.run["id"])
    assert {item["error"]["code"] for item in body["issues"]} == {code}
    assert all(item["explanation"] is None for item in body["issues"])


def test_answer_after_a_fallback(check, claude, explain):
    check(BAD, HEIGHT)

    def respond(content):
        text = json.dumps({"explanations": claude.write(content)})
        return claude.message(
            [
                {
                    "type": "fallback",
                    "from": {"model": "claude-opus-5-6"},
                    "to": {"model": "claude-opus-4-8"},
                },
                {"type": "text", "text": text},
            ],
            model="claude-opus-4-8",
        )

    claude.respond = respond
    body = explain(check.run["id"])
    assert body["issues"][0]["explanation"]["model"] == "claude-opus-4-8"


def test_only_unreliable_explanations_are_refused(check, claude, explain):
    check(BAD, HEIGHT, SIZE)

    def write(content):
        first, *rest = content["issues"]
        invented = explain_issue(first, explanation="About 4711 plants died.")
        stranger = explain_issue(first, issue_id=str(uuid.uuid4()))
        return [invented, stranger, *(explain_issue(issue) for issue in rest)]

    claude.write = write
    first, *rest = explain(check.run["id"])["issues"]
    assert (first["status"], first["explanation"]) == ("failed", None)
    assert first["error"]["code"] == "explanation_not_reliable"
    assert {item["status"] for item in rest} == {"completed"}


@pytest.mark.parametrize("copies", [0, 2])
def test_missing_or_repeated_answers(check, claude, explain, copies):
    check(BAD, HEIGHT)
    claude.write = lambda content: [explain_issue(content["issues"][0])] * copies
    first = explain(check.run["id"])["issues"][0]
    assert first["error"]["code"] == "explanation_not_reliable"


def test_long_reports_take_several_requests(check, claude, explain):
    header = "Plant ID," + ",".join(f"c{i}" for i in range(12)) + "\n"
    row = "P1," + "," * 11 + "\n"
    columns = [{"position": 1, "role": "sample_id"}]
    check(header + row, HEIGHT, columns=columns)
    first = explain(check.run["id"])
    assert first["total"] == 13
    assert (first["totals"]["completed"], first["totals"]["not_requested"]) == (10, 3)
    # The most severe come first.
    assert [i["status"] for i in first["issues"][:10]] == ["completed"] * 10
    assert explain(check.run["id"])["totals"]["completed"] == 13
    assert [len(sent["issues"]) for sent in claude.sent] == [10, 3]


def test_pending_issues_are_not_requested_twice(check, claude, explain, saved, lab):
    check(BAD, HEIGHT)
    run_id = check.run["id"]
    respond, seen = claude.respond, {}

    def during(content):  # another researcher clicks while Claude is answering
        claude.respond = respond
        seen["totals"] = explain(run_id)["totals"]
        return respond(content)

    claude.respond = during
    body = explain(run_id)
    assert seen["totals"]["pending"] == body["total"] == body["totals"]["completed"]
    assert len(claude.requests) == 1

    # A request that the server never finished can be repeated after a while.
    for age, requests in ((5, 1), (30, 2)):
        with lab.env.app.state.session_factory() as session:
            session.execute(
                update(IssueExplanation).values(
                    status=ExplanationStatus.PENDING,
                    created_at=utc_now() - timedelta(minutes=age),
                )
            )
            session.commit()
        explain(run_id)
        assert len(claude.requests) == requests


def test_unexpected_error_does_not_stay_pending(check, claude, explain, monkeypatch):
    check(BAD, HEIGHT)

    def crash(*_args):
        raise RuntimeError("secret detail")

    monkeypatch.setattr(service_module, "_check", crash)
    body = explain(check.run["id"])
    assert body["issues"][0]["error"]["code"] == "explanation_failed"
    assert "secret" not in json.dumps(body)


@pytest.mark.parametrize("version", [None, CONSENT_VERSION + 1])
def test_nothing_is_sent_without_consent(check, claude, lab, saved, monkeypatch, version):
    check(BAD, HEIGHT)
    if version:  # the text has changed since
        monkeypatch.setattr(consent_module, "CONSENT_VERSION", version)
    else:
        assert lab.env.client.delete("/api/v1/ai-consent").status_code == 200
    run_id = check.run["id"]
    response = lab.client.post(f"{lab.base}/validation-runs/{run_id}/explain")
    assert_error(response, 403, "ai_consent_required")
    assert claude.requests == []
    assert saved(run_id)["totals"]["not_requested"] == saved(run_id, "report")["total"]


def test_off_without_a_key(check, lab, saved, monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "found-on-this-computer")
    lab.env.app.state.claude = ClaudeClient(lab.env.settings)
    check(BAD, HEIGHT)
    run_id = check.run["id"]
    response = lab.client.post(f"{lab.base}/validation-runs/{run_id}/explain")
    assert_error(response, 409, "explanations_not_configured")
    assert saved(run_id)["totals"]["not_requested"] == saved(run_id, "report")["total"]


def test_clean_run_needs_no_claude(check, claude, explain):
    check(GOOD, HEIGHT)
    assert explain(check.run["id"])["issues"] == []
    assert claude.requests == []


def test_access_and_isolation(check, claude, lab, other_project):
    check(BAD, HEIGHT)
    other = f"/api/projects/{other_project}/validation-runs/{check.run['id']}"
    mine = f"{lab.base}/validation-runs/{check.run['id']}"
    mallory = {"X-User-Id": "mallory"}
    for method, path in (("POST", "explain"), ("GET", "explanations")):
        response = lab.client.request(method, f"{other}/{path}")
        assert_error(response, 404, "validation_run_not_found")
        response = lab.client.request(method, f"{mine}/{path}", headers=mallory)
        assert response.status_code == 403
    assert claude.requests == []


def test_content_and_key_are_never_logged(check, claude, explain, caplog):
    caplog.set_level(logging.INFO)
    check(BAD, HEIGHT, SIZE)
    claude.write = lambda content: [
        explain_issue(i, explanation="Privatewording") for i in content["issues"]
    ]
    explain(check.run["id"])
    assert "Explanations run=" in caplog.text
    for value in ("Privatewording", "k-test", "Height"):
        assert value not in caplog.text


# The reliability checks on their own


SUPPLIED = json.dumps({
    "rows": [12, 40], "mean": 13.3333, "start": "2026-01-05", "big": 1200,
    "note": "See Lee et al. for CO2 levels; 5.0 cm",
})  # fmt: skip


def problem(**changes):
    text = explain_issue({"issue_id": "i"}, **changes)
    del text["issue_id"]
    return find_problem(
        ExplanationText(**text), supplied=SUPPLIED, source_ids={"R1", "B1"}
    )


@pytest.mark.parametrize(
    "text",
    [
        "Rows 12 and 40 differ.",
        "The mean is about 13.3, or 13.33.",
        "It started on 5 January 2026.",
        "It was 1,200 or 5 cm.",
        "Lee et al. measured CO2 near P7.",
        "You could correct the value after checking it.",
    ],
)
def test_supplied_facts_are_accepted(text):
    assert problem(explanation=text, source_ids=["R1"]) is None


@pytest.mark.parametrize(
    "changes, reason",
    [
        ({"explanation": "Rows 12 and 41 differ."}, "unknown_number"),
        ({"implications": "Typical values are 13.4."}, "unknown_number"),
        ({"possible_causes": ["It may be 25% too high."]}, "unknown_number"),
        ({"recommendations": ["Read Smith (2020)."]}, "unknown_number"),
        ({"uncertainty": "See https://example.org"}, "unknown_citation"),
        ({"source_ids": ["R2"]}, "unknown_source"),
        ({"explanation": "I have corrected the value."}, "claimed_change"),
        ({"explanation": "We've already removed the row."}, "claimed_change"),
        ({"explanation": " "}, "incomplete"),
        ({"recommendations": []}, "incomplete"),
        ({"implications": "a" * 3001}, "too_long"),
        ({"possible_causes": ["a"] * 9}, "too_long"),
    ],
)
def test_unreliable_text_is_refused(changes, reason):
    assert problem(**changes) == reason
