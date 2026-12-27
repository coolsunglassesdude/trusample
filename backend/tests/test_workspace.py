"""Projects, experiments, the dashboard and activity, as the frontend asks for them."""

import re
import uuid

import pytest
from sqlalchemy import delete, event, select

from app.database.models import ActivityEvent, Project, ProjectMember

BOB = {"X-User-Id": "bob"}
TIME = re.compile(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d\.\d{3}Z")
INPUT = {
    "name": "Wheat", "description": "Nitrogen trial", "category": "Agriculture",
    "status": "active",
}  # fmt: skip
CSV = b"Plant ID,Height (cm)\nP1,5\nP2,6\nP3,7\nP4,\nP5,x\n"  # x is a warning


class Api:
    def __init__(self, env):
        self.env = env

    def call(self, method, path, status=200, **options):
        response = self.env.client.request(method, f"/api/v1{path}", **options)
        assert response.status_code == status, response.text
        return response.json()

    def get(self, path, **params):
        return self.call("GET", path, params=params)

    def project(self, **changes):
        return self.call("POST", "/projects", 201, json=INPUT | changes)

    def experiment(self, project, name="Field trial", description=""):
        body = {"name": name, "description": description}
        path = f"/projects/{project['id']}/experiments"
        return self.call("POST", path, 201, json=body)

    def overview(self, project):
        return self.get(f"/projects/{project['id']}/overview")

    # Documents, datasets and runs only have the older endpoints for now.

    def older(self, method, project, path, status=201, **options):
        url = f"/api/projects/{project['id']}/{path}"
        response = self.env.client.request(method, url, **options)
        assert response.status_code == status, response.text
        return response.json()

    def file(self, project, name, content=CSV, mime="text/csv"):
        response = self.env.upload((name, content, mime), project=project["id"])
        [file] = response.json()["accepted"]
        return file["id"]

    def dataset(self, project, experiment, name="yield.csv", replaces=None):
        """Register a dataset, which also runs the first validation."""
        body = {
            "experiment_id": experiment["id"],
            "file_id": self.file(project, name),
            "replaces_dataset_id": replaces and replaces["id"],
        }
        return self.older("POST", project, "datasets", json=body)

    def runs(self, project, dataset):
        path = f"datasets/{dataset['id']}/validation-runs"
        return self.older("GET", project, path, 200)["runs"]


@pytest.fixture
def api(env):
    # Every test environment starts with one project, made without the API.
    with env.app.state.session_factory() as session:
        session.execute(delete(ProjectMember))
        session.execute(delete(Project))
        session.commit()
    return Api(env)


# Projects


def test_create_read_and_update(api):
    created = api.project(name="  Wheat ", description=" Line 1\nLine 2 ")
    assert created == {
        "id": created["id"], "name": "Wheat", "description": "Line 1\nLine 2",
        "category": "Agriculture", "status": "active",
        "createdAt": created["createdAt"], "updatedAt": created["createdAt"],
    }  # fmt: skip
    assert TIME.fullmatch(created["createdAt"])
    path = f"/projects/{created['id']}"
    assert api.get(path) == created

    change = {
        "name": "Barley", "description": "", "category": "Medicine & Health",
        "status": "paused",
    }  # fmt: skip
    updated = api.call("PUT", path, json=change)
    assert updated == created | change | {"updatedAt": updated["updatedAt"]}
    assert updated["updatedAt"] >= created["updatedAt"]
    assert api.get(path) == updated


def test_every_status_and_category_of_the_frontend(api):
    # PROJECT_STATUSES and RESEARCH_CATEGORIES in the frontend's src/types/project.ts
    for status in ("active", "paused", "completed"):
        assert api.project(status=status)["status"] == status
    for category in (
        "Agriculture", "Biology", "Chemistry", "Environmental Science",
        "Materials Science", "Medicine & Health", "Physics", "Psychology", "Other",
    ):  # fmt: skip
        assert api.project(category=category)["category"] == category


@pytest.mark.parametrize(
    "change, message",
    [
        ({"name": "  "}, "Enter a name."),
        ({"name": "a\nb"}, "Write the name on one line."),
        ({"name": "a\x00"}, "The text has characters that can't be stored."),
        ({"name": "a" * 121}, "name: String should have at most 120 characters"),
        (
            {"description": "a" * 501},
            "description: String should have at most 500 characters",
        ),
        ({"description": "a\x00"}, "The text has characters that can't be stored."),
        ({"status": "archived"}, None),
        ({"category": "biology"}, None),
        ({"id": str(uuid.uuid4())}, None),
    ],
)
def test_invalid_projects_are_refused(api, change, message):
    project = api.project()
    for method, path in (("POST", "/projects"), ("PUT", f"/projects/{project['id']}")):
        error = api.call(method, path, 422, json=INPUT | change)
        assert error["code"] == "invalid"
        assert message in (None, error["message"])
    assert len(api.get("/projects")) == 1
    assert api.get(f"/projects/{project['id']}") == project


def test_limits_are_inclusive(api):
    assert api.project(name="a" * 120, description="b" * 500)["name"] == "a" * 120


def test_projects_are_listed_by_latest_activity(api):
    first, second = api.project(name="First"), api.project(name="Second")
    assert [p["name"] for p in api.get("/projects")] == ["Second", "First"]
    api.experiment(first)
    listed = api.get("/projects")
    assert [p["name"] for p in listed] == ["First", "Second"]
    assert listed[1] == second | {
        "experimentCount": 0, "datasetCount": 0, "lastActivityAt": second["createdAt"],
    }  # fmt: skip
    assert listed[0]["experimentCount"] == 1
    updated = api.get(f"/projects/{first['id']}")["updatedAt"]
    assert listed[0]["lastActivityAt"] == updated >= second["createdAt"]


def test_projects_without_recorded_activity_use_their_last_change(env):
    # Such as those that were created before activity was recorded.
    [project] = Api(env).get("/projects")
    assert project["lastActivityAt"] == project["updatedAt"] == project["createdAt"]
    assert (project["category"], project["status"]) == ("Other", "active")


# Experiments


def test_experiments(api):
    project = api.project()
    path = f"/projects/{project['id']}/experiments"
    assert api.get(path) == []
    first = api.experiment(project, " Field ", " Two\nblocks ")
    assert first == {
        "id": first["id"], "projectId": project["id"], "name": "Field",
        "description": "Two\nblocks", "createdAt": first["createdAt"],
    }  # fmt: skip
    second = api.experiment(project, "Pots")
    assert api.get(path) == [first, second]
    # Adding an experiment is a change to the project.
    assert api.get(f"/projects/{project['id']}")["updatedAt"] > project["updatedAt"]


@pytest.mark.parametrize(
    "body",
    [
        {"name": " ", "description": ""},
        {"name": "a" * 121, "description": ""},
        {"name": "a", "description": "b" * 501},
        {"name": "a"},
    ],
)
def test_invalid_experiments_are_refused(api, body):
    project = api.project()
    path = f"/projects/{project['id']}/experiments"
    assert api.call("POST", path, 422, json=body)["code"] == "invalid"
    assert api.get(path) == []
    assert api.get(f"/projects/{project['id']}") == project


# Overviews


def test_an_empty_workspace(api):
    assert api.get("/projects") == []
    assert api.get("/dashboard") == {
        "statistics": {
            "projects": 0, "datasets": 0, "validationRuns": 0, "issuesRequiringReview": 0,
        },
        "recentProjects": [], "recentActivity": [], "recentRuns": [],
    }  # fmt: skip
    assert api.get("/activity") == {"items": [], "total": 0}


def test_an_empty_project(api):
    project = api.project()
    overview = api.overview(project)
    [event] = overview.pop("recentActivity")
    assert event["type"] == "project_created"
    assert overview == {
        "statistics": {
            "experiments": 0, "datasets": 0, "validationRuns": 0, "openFindings": 0,
        },
        "experiments": [],
        "brain": {
            "status": "empty", "totalDocuments": 0, "methodologyDocuments": 0,
            "contextDocuments": 0,
        },
        "recentUploads": [], "recentRuns": [],
    }  # fmt: skip


def test_overview_of_a_project_with_data(api):
    project = api.project()
    used = api.experiment(project, "Field")
    unused = api.experiment(project, "Pots")
    first = api.dataset(project, used, "yield.csv")
    second = api.dataset(project, used, "yield_v2.csv", replaces=first)
    other = api.dataset(project, used, "soil.csv")
    [run] = api.runs(project, other)
    open_findings = 0
    for dataset in (second, other):  # the first was replaced, so it no longer counts
        [latest] = api.runs(project, dataset)
        open_findings += latest["totals"]["error"] + latest["totals"]["warning"]
    assert open_findings > 0

    overview = api.overview(project)
    assert overview["statistics"] == {
        "experiments": 2, "datasets": 2, "validationRuns": 3,
        "openFindings": open_findings,
    }  # fmt: skip
    assert overview["experiments"] == [
        used | {"methodology": None, "datasetCount": 2, "latestRunStatus": "completed"},
        unused | {"methodology": None, "datasetCount": 0, "latestRunStatus": None},
    ]
    uploads = overview["recentUploads"]
    assert [(u["datasetId"], u["name"], u["version"], u["filename"]) for u in uploads] == [
        (other["id"], "soil", 1, "soil.csv"),
        # Both versions belong to one dataset, with one name.
        (first["id"], "yield", 2, "yield_v2.csv"),
        (first["id"], "yield", 1, "yield.csv"),
    ]
    assert all(TIME.fullmatch(upload["uploadedAt"]) for upload in uploads)
    newest = overview["recentRuns"][0]
    assert TIME.fullmatch(newest.pop("startedAt"))
    assert newest == {
        "id": run["id"], "projectId": project["id"], "projectName": "Wheat",
        "experimentId": used["id"],
        "dataset": {"datasetId": other["id"], "name": "soil", "version": 1},
        "methodology": None, "status": "completed",
        "findingCounts": run["totals"] | {"needs_review": 0},
    }  # fmt: skip
    assert overview["recentRuns"][1]["dataset"]["version"] == 2


def test_only_the_latest_completed_run_counts(api, monkeypatch):
    project = api.project()
    experiment = api.experiment(project)
    dataset = api.dataset(project, experiment)
    before = api.overview(project)["statistics"]
    path = f"datasets/{dataset['id']}/validation-runs"
    api.older("POST", project, path)
    after = api.overview(project)["statistics"]
    assert after == before | {"validationRuns": 2}

    def fail(*_):
        raise RuntimeError

    monkeypatch.setattr("app.validation.service.run_general_checks", fail)
    api.older("POST", project, path)
    overview = api.overview(project)
    assert overview["statistics"] == before | {"validationRuns": 3}
    assert overview["recentRuns"][0]["status"] == "failed"
    assert overview["recentRuns"][0]["findingCounts"] is None
    assert overview["experiments"][0]["latestRunStatus"] == "failed"


def test_methodology_and_brain(api):
    project = api.project()
    experiment = api.experiment(project)
    base = f"experiments/{experiment['id']}/methodology/versions"
    draft = api.older("POST", project, base)
    overview = api.overview(project)
    [summary] = overview["experiments"]
    assert summary["methodology"] == {
        "documentId": draft["id"], "filename": "Methodology", "version": 1,
        "verified": False,
    }  # fmt: skip
    assert overview["brain"]["status"] == "needs_review"

    plan = api.file(project, "plan.txt", b"Methods\nHeight was measured.\n", "text/plain")
    requirement = {
        "kind": "variable", "value": {"name": "Height"}, "source_file_id": plan,
    }  # fmt: skip
    api.older("POST", project, f"{base}/1/requirements", json=requirement)
    api.older("POST", project, f"{base}/1/activate", 200)
    paper = api.file(project, "paper.txt", b"Background\nPlants grow.\n", "text/plain")
    for item in ({"file_id": paper}, {"content": "A note is not a document."}):
        body = {"kind": "background", "title": "T", **item}
        api.older("POST", project, "research", json=body)
    dataset = api.dataset(project, experiment)

    overview = api.overview(project)
    methodology = {
        "documentId": draft["id"], "filename": "plan.txt", "version": 1, "verified": True,
    }  # fmt: skip
    assert overview["experiments"][0]["methodology"] == methodology
    assert overview["recentRuns"][0]["methodology"] == methodology
    assert overview["recentRuns"][0]["dataset"]["datasetId"] == dataset["id"]
    assert overview["brain"] == {
        "status": "ready", "totalDocuments": 2, "methodologyDocuments": 1,
        "contextDocuments": 1,
    }  # fmt: skip

    broken = api.file(project, "scan.pdf", b"%PDF-1.4 broken", "application/pdf")
    body = {"kind": "document", "title": "Scan", "file_id": broken}
    api.older("POST", project, "research", json=body)
    assert api.overview(project)["brain"]["status"] == "needs_review"


def test_dashboard(api):
    projects = [api.project(name=f"P{n}") for n in range(5)]
    for project in projects[:2]:
        experiment = api.experiment(project)
        for _ in range(3):
            api.dataset(project, experiment)
    dashboard = api.get("/dashboard")
    findings = [api.overview(p)["statistics"]["openFindings"] for p in projects]
    assert dashboard["statistics"] == {
        "projects": 5, "datasets": 6, "validationRuns": 6,
        "issuesRequiringReview": sum(findings),
    }  # fmt: skip
    assert sum(findings) > 0
    assert dashboard["recentProjects"] == api.get("/projects")[:4]
    assert [p["name"] for p in dashboard["recentProjects"]] == ["P1", "P0", "P4", "P3"]
    assert [r["projectName"] for r in dashboard["recentRuns"]] == ["P1"] * 3 + ["P0"] * 2
    assert len(dashboard["recentActivity"]) == 7  # 5 projects and 2 experiments
    assert dashboard["recentActivity"] == api.get("/activity")["items"]


def test_lists_are_limited(api):
    project = api.project()
    for number in range(9):
        api.experiment(project, f"E{number}")
    assert len(api.overview(project)["recentActivity"]) == 6
    assert len(api.get("/dashboard")["recentActivity"]) == 8
    assert api.get("/activity")["total"] == 10


def test_the_number_of_queries_does_not_grow_with_the_projects(api):
    queries = []
    event.listen(
        api.env.app.state.engine, "before_cursor_execute", lambda *_: queries.append(1)
    )

    def count(path):
        queries.clear()
        api.get(path)
        return len(queries)

    def add_projects():
        for _ in range(3):
            api.experiment(api.project())
        return count("/projects"), count("/dashboard")

    assert add_projects() == add_projects()


# Activity


def test_activity_describes_what_happened(api):
    project = api.project(name="Before")
    experiment = api.experiment(project, "Field")
    path = f"/projects/{project['id']}"
    api.call("PUT", path, json=INPUT | {"name": "After"})
    body = api.get("/activity")
    assert body["total"] == 3
    assert [(e["type"], e["subject"]) for e in body["items"]] == [
        ("project_updated", "After"),
        ("experiment_added", experiment["name"]),
        ("project_created", "Before"),
    ]
    # Every event shows the project's present name.
    assert {(e["projectId"], e["projectName"]) for e in body["items"]} == {
        (project["id"], "After")
    }
    assert set(body["items"][0]) == {
        "id", "type", "projectId", "projectName", "subject", "occurredAt",
    }  # fmt: skip
    assert TIME.fullmatch(body["items"][0]["occurredAt"])


def test_activity_filters_and_pages(api):
    one, two = api.project(name="One"), api.project(name="Two")
    for number in range(4):
        api.experiment(one, f"E{number}")
    assert api.get("/activity", projectId=two["id"])["total"] == 1
    assert api.get("/activity", type="project_created")["total"] == 2
    both = {"projectId": one["id"], "type": "experiment_added"}
    pages = [api.get("/activity", **both, page=n, pageSize=3) for n in (1, 2, 3)]
    assert [page["total"] for page in pages] == [4, 4, 4]
    assert [[e["subject"] for e in page["items"]] for page in pages] == [
        ["E3", "E2", "E1"], ["E0"], [],
    ]  # fmt: skip
    # The address of the page can hold anything.
    for unknown in ("nonsense", str(uuid.uuid4())):
        assert api.get("/activity", projectId=unknown) == {"items": [], "total": 0}
    for bad in ({"page": 0}, {"pageSize": 0}, {"pageSize": 101}, {"type": "x"}):
        assert api.call("GET", "/activity", 422, params=bad)["code"] == "invalid"


def test_a_failed_change_leaves_no_activity(api, monkeypatch):
    project = api.project()

    def fail(*_args, **_options):
        raise RuntimeError

    monkeypatch.setattr("app.project_brain.projects.record_activity", fail)
    monkeypatch.setattr("app.project_brain.experiments.record_activity", fail)
    path = f"/projects/{project['id']}"
    assert api.call("POST", "/projects", 500, json=INPUT)["code"] == "unknown"
    api.call("PUT", path, 500, json=INPUT | {"name": "New"})
    body = {"name": "E", "description": ""}
    api.call("POST", f"{path}/experiments", 500, json=body)
    assert [p["name"] for p in api.get("/projects")] == ["Wheat"]
    assert api.get(path) == project
    assert api.get(f"{path}/experiments") == []


# Access


def test_other_users_see_nothing(api):
    project = api.project()
    api.dataset(project, api.experiment(project))
    path = f"/projects/{project['id']}"
    bob = {"headers": BOB}
    experiment = {"name": "E", "description": ""}
    assert api.call("GET", "/projects", **bob) == []
    assert api.call("GET", "/dashboard", **bob)["statistics"]["datasets"] == 0
    for filters in ({}, {"projectId": project["id"]}):
        found = api.call("GET", "/activity", params=filters, **bob)
        assert found == {"items": [], "total": 0}

    # The same answer as for a project that does not exist.
    for other, options in ((path, bob), (f"/projects/{uuid.uuid4()}", {})):
        for method, end, body in (
            ("GET", "", None),
            ("PUT", "", INPUT),
            ("GET", "/overview", None),
            ("GET", "/experiments", None),
            ("POST", "/experiments", experiment),
        ):
            error = api.call(method, other + end, 404, json=body, **options)
            assert error == {
                "code": "not_found", "message": "This project does not exist.",
            }  # fmt: skip
    assert api.call("GET", "/projects/nonsense", 404)["code"] == "not_found"
    assert api.get(path)["name"] == "Wheat"


def test_sign_in_is_required(make_env):
    client = make_env(auth_mode="disabled").client
    for path in ("/projects", "/dashboard", "/activity"):
        assert client.get(f"/api/v1{path}").json()["code"] == "unavailable"


# The older endpoints


def test_older_endpoints_are_unchanged_and_share_the_records(api):
    response = api.env.client.post("/api/projects", json={"name": "Older"})
    older = response.json()
    assert set(older) == {"id", "name", "created_at"}
    experiment = api.older("POST", older, "experiments", json={"name": "E"})
    assert set(experiment) == {"id", "project_id", "name", "created_by", "created_at"}
    project = api.get(f"/projects/{older['id']}")
    assert (project["name"], project["description"], project["category"]) == (
        "Older", "", "Other",
    )  # fmt: skip
    with api.env.app.state.session_factory() as session:
        types = [e.type.value for e in session.scalars(select(ActivityEvent))]
    assert sorted(types) == ["experiment_added", "project_created"]

    refused = api.env.client.post("/api/projects", json=INPUT)
    assert refused.status_code == 422
    created = api.project()
    listed = api.env.client.get("/api/projects").json()["projects"]
    assert {"id": created["id"], "name": "Wheat"}.items() <= listed[0].items()
