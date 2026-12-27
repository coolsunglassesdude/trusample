"""The researcher's whole workflow through the API, as the frontend will use it."""

import hashlib

from test_explanations import claude  # noqa: F401  (a fixture)
from test_mapping import lab  # noqa: F401  (claude needs it)

PLAN = (
    b"Methods\nA total of 4 plants were included in the study. "
    b"Plant height was measured every week. The experiment lasted 2 weeks.\n"
)
DATA = (
    b"Plant ID,Date,Height (cm)\n"
    b"P1,2026-01-01,5\nP1,2026-01-08,6\nP1,2026-01-15,7\n"
    b"P2,2026-01-01,5\nP2,2026-01-08,oops\nP2,2026-01-15,\n"
)


def test_from_project_to_explained_report(env, claude):  # noqa: F811
    def call(method, path, status=200, **options):
        response = env.client.request(method, path, **options)
        assert response.status_code == status, response.text
        return response.json()

    # 1. Project and experiment
    project = call("POST", "/api/projects", 201, json={"name": "Growth"})
    base = f"/api/projects/{project['id']}"
    experiment = call("POST", f"{base}/experiments", 201, json={"name": "Trial"})

    # 2. Files
    uploads = [("plan.txt", PLAN, "text/plain"), ("data.csv", DATA, "text/csv")]
    accepted = env.upload(*uploads, project=project["id"]).json()["accepted"]
    files = {item["original_filename"]: item["id"] for item in accepted}

    # 3. Project Brain, which has no methodology yet
    note = {"kind": "note", "title": "Heating", "content": "It was cold in week 2."}
    call("POST", f"{base}/research", 201, json=note)
    assert call("GET", f"{base}/brain")["project"]["name"] == "Growth"

    # 4. Suggested requirements, each decided by the researcher
    methodology = f"{base}/experiments/{experiment['id']}/methodology"
    draft = call("POST", f"{methodology}/versions", 201)
    version = f"{methodology}/versions/{draft['version']}"
    source = {"source_file_id": files["plan.txt"]}
    suggested = call("POST", f"{version}/suggestions", 201, json=source)["added"]
    assert {item["kind"] for item in suggested} == {
        "sample_size", "variable", "measurement_interval", "duration",
    }  # fmt: skip
    refused = env.client.post(f"{version}/activate")
    assert refused.status_code == 409  # nothing counts until it is reviewed
    for item in suggested:
        decision = "rejected" if item["kind"] == "duration" else "verified"
        url = f"{version}/requirements/{item['id']}"
        if item["kind"] == "variable":  # the document did not state the unit
            call("PATCH", url, json={"value": item["value"] | {"unit": "cm"}})
        call("POST", f"{url}/review", json={"decision": decision})
    call("POST", f"{version}/activate")
    active = call("GET", methodology)["requirements"]
    assert len(active) == 3 and all(r["review_status"] == "verified" for r in active)

    # 5. Dataset, columns and mapping
    body = {"experiment_id": experiment["id"], "file_id": files["data.csv"]}
    dataset = call("POST", f"{base}/datasets", 201, json=body)
    url = f"{base}/datasets/{dataset['id']}"
    assert len(call("GET", f"{url}/preview")["rows"]) == 6
    mapping = call("GET", f"{url}/mapping")
    confirmed = [
        {"position": column["position"]}
        | {key: column["suggestion"][key] for key in ("role", "variable", "unit")}
        for column in mapping["columns"]
    ]
    body = {"methodology_version": mapping["methodology_version"], "columns": confirmed}
    assert call("PUT", f"{url}/mapping", json=body)["issues"] == []

    # 6 and 7. Validation and the consolidated report
    run = call("POST", f"{url}/validation-runs", 201)
    assert run["status"] == "completed"
    run_url = f"{base}/validation-runs/{run['id']}"
    report = call("GET", f"{run_url}/report")
    found = {issue["issue_type"]: issue["severity"] for issue in report["issues"]}
    assert found == {
        "invalid_number": "error",
        "sample_size_mismatch": "error",
        "missing_values": "warning",
    }

    # 8. Explanations (simulated Claude), beside the unchanged findings
    explained = call("POST", f"{run_url}/explain")
    assert explained["totals"]["completed"] == 3
    assert [item["issue"] for item in explained["issues"]] == report["issues"]
    assert call("GET", f"{run_url}/explanations") == explained
    assert call("GET", f"{run_url}/report") == report

    # The originals are still exactly what was uploaded.
    stored = {hashlib.sha256(f.read_bytes()).digest() for f in env.stored_files()}
    assert stored == {hashlib.sha256(content).digest() for content in (PLAN, DATA)}
