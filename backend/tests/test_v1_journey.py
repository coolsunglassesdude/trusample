"""The whole way from signing up to the PDF, with real accounts and a second person."""

import uuid

import pytest
from test_v1_accounts import accounts, fast, make_accounts  # noqa: F401
from test_v1_explanations import NOTES, claude, states  # noqa: F401
from test_v1_reports import Reporting

BEN = "ben@example.org"
PROJECT = {
    "name": "Wheat", "description": "", "category": "Agriculture", "status": "active",
}  # fmt: skip


@pytest.fixture
def lab(accounts):  # noqa: F811
    """Ana, signed in, with a new project."""
    accounts.account()
    accounts.sign_in()
    accounts.env.client = accounts.client
    created = accounts.client.post("/api/v1/projects", json=PROJECT)
    accounts.env.project_id = created.json()["id"]
    return Reporting(accounts.env)


@pytest.fixture
def ben(lab, accounts):  # noqa: F811
    """A second person with a project of their own."""
    accounts.account(BEN)
    browser = accounts.browser()
    accounts.sign_in(BEN, client=browser)
    return browser


@pytest.fixture
def records(lab, claude):  # noqa: F811
    """One of everything in Ana's project, as paths below a project."""
    plan = lab.plan()
    lab.context("review.txt", NOTES)
    ref = lab.ready()
    lab.prepare(ref)
    findings = [finding["id"] for finding in lab.finished(ref)["findings"]]
    lab.review(findings[0], "action_required")
    explained = lab.explained(findings)
    assert set(states(explained)) == {"completed"}
    explanation = explained["explanations"][0]["versions"][0]["id"]
    lab.feedback(explanation)
    report = lab.written("combined")
    assert report["status"] == "ready"
    requirement = lab.on({"id": plan})["requirements"][0]["id"]
    return {
        "document_id": plan, "requirement_id": requirement,
        "dataset_id": ref["datasetId"], "version": 1, "run_id": "VR-0001",
        "finding_id": findings[0], "explanation_id": explanation,
        "report_id": report["id"],
    }  # fmt: skip


# A valid body for every change, so that only the owner can be the reason for a refusal.
def body(path, method, records):
    selection = {"methodologyId": None}
    run = {
        **selection, "datasetId": records["dataset_id"], "version": 1,
        "type": "general", "checks": ["missing_data"],
    }  # fmt: skip
    bodies = {
        "PUT /projects/{project_id}": PROJECT,
        "POST /experiments": {"name": "Mine", "description": ""},
        "POST /requirements": {"kind": "sample_size", "statement": "4 plots"},
        "PUT /requirements/{requirement_id}": {"decision": "rejected"},
        "PUT /mappings": {**selection, "column": "plot", "variable": None},
        "POST /confirm-suggested": selection,
        "POST /research-set": selection,
        "POST /validation-runs": run,
        "PUT /review": {"status": "reviewed"},
        "POST /explanations": {"findingIds": [records["finding_id"]]},
        "PUT /feedback": {"rating": "helpful", "note": ""},
        "POST /reports": {"type": "validation"},
    }
    return next(
        (b for end, b in bodies.items() if f"{method} {path}".startswith(end.split()[0])
         and path.endswith(end.split()[1])),
        None,
    )  # fmt: skip


def project_calls(app):
    for path, methods in app.openapi()["paths"].items():
        if path.startswith("/api/v1/projects/{project_id}"):
            for method, operation in methods.items():
                yield method.upper(), path.removeprefix("/api/v1"), operation


def test_from_signing_up_to_the_pdf(lab, records):
    pdf = lab.pdf()
    assert pdf.status_code == 200
    assert pdf.content.startswith(b"%PDF")

    dashboard = lab.call("GET", "/dashboard")
    assert dashboard["statistics"] == {
        "projects": 1, "datasets": 1, "validationRuns": 1, "issuesRequiringReview": 3,
    }  # fmt: skip
    assert dashboard["recentRuns"][0]["id"] == "VR-0001"
    events = [event["type"] for event in lab.call("GET", "/activity")["items"]]
    assert events[0] == "report_generated"
    assert events[-1] == "project_created"


def test_a_second_person_reaches_nothing(lab, ben, records):
    assert ben.get("/api/v1/projects").json() == []
    assert ben.get("/api/v1/activity").json() == {"items": [], "total": 0}
    own = ben.post("/api/v1/projects", json=PROJECT).json()["id"]
    before = lab.call("GET", "/activity")

    tried = 0
    for method, path, operation in project_calls(lab.env.app):
        content = operation.get("requestBody", {}).get("content", {})
        options = {"json": body(path, method, records)}
        if "multipart/form-data" in content:
            options = {
                "files": {"file": ("a.csv", b"a,b\n1,2\n")},
                "data": {"category": "research_context", "name": "Mine"},
            }
        elif content:
            assert options["json"] is not None, f"Add a body for {method} {path}"
        # Through Ana's project, and with her IDs through a project of one's own.
        projects = [lab.project.removeprefix("/projects/")]
        if path.count("{") > 1:
            projects.append(own)
        for project in projects:
            url = path.format(project_id=project, **records)
            answer = ben.request(method, f"/api/v1{url}", **options)
            assert answer.status_code == 404, (method, path, answer.text)
            assert answer.json()["code"] == "not_found"
            tried += 1
    assert tried > 50

    assert lab.call("GET", "/activity") == before
    assert lab.report("RP-0001")["status"] == "ready"
    assert lab.on({"id": records["document_id"]})["verified"] is True


def test_an_address_of_the_wrong_form_says_what_is_missing(lab):
    def missing(path):
        return lab.call("GET", path, 404)["message"]

    assert missing("/projects/nonsense") == "This project does not exist."
    datasets = f"{lab.project}/datasets"
    assert missing(f"{datasets}/x/versions/1") == "This dataset does not exist."
    version = f"{datasets}/{uuid.uuid4()}/versions/x"
    assert missing(version) == "This dataset version does not exist."


def test_without_a_session_only_accounts_answer(accounts):  # noqa: F811
    app = accounts.env.app
    for path, methods in app.openapi()["paths"].items():
        if path.startswith("/api/v1/auth/"):
            continue
        ids = {part[1:-1]: uuid.uuid4() for part in path.split("/") if part[:1] == "{"}
        for method in methods:
            answer = accounts.client.request(method, path.format(**ids))
            assert answer.status_code == 401, (method, path)
