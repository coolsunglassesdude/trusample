import uuid

import pytest
from conftest import CSV

from app.database.models import Experiment, Project, ProjectMember


@pytest.fixture
def other_project(env):
    """A second project that alice can also access."""
    project_id = uuid.uuid4()
    with env.app.state.session_factory() as session:
        session.add(Project(id=project_id, name="Other"))
        session.flush()
        session.add(ProjectMember(project_id=project_id, user_id="alice"))
        session.commit()
    return project_id


def test_files_are_listed_newest_first_within_one_project(env, other_project):
    env.upload(("a.csv", CSV, "text/csv"))
    env.upload(("a.csv", CSV + b"P3,1\r\n", "text/csv"))
    env.upload(("elsewhere.csv", CSV, "text/csv"), project=other_project)

    response = env.client.get(f"/api/projects/{env.project_id}/files")

    assert response.status_code == 200
    body = response.json()
    assert body["total"] == 2
    assert [(f["original_filename"], f["version"]) for f in body["files"]] == [
        ("a.csv", 2),
        ("a.csv", 1),
    ]
    assert "storage" not in response.text


def test_file_list_pages(env):
    for number in range(3):
        env.upload((f"{number}.csv", CSV, "text/csv"))
    url = f"/api/projects/{env.project_id}/files"

    first = env.client.get(url, params={"limit": 2}).json()
    second = env.client.get(url, params={"limit": 2, "offset": 2}).json()

    assert (first["total"], second["total"]) == (3, 3)
    names = [f["original_filename"] for f in first["files"] + second["files"]]
    assert names == ["2.csv", "1.csv", "0.csv"]
    assert env.client.get(url, params={"limit": 0}).status_code == 422
    assert env.client.get(url, params={"limit": 201}).status_code == 422


def test_create_and_list_experiments(env, other_project):
    url = f"/api/projects/{env.project_id}/experiments"
    created = env.client.post(url, json={"name": "  Light study  "})

    assert created.status_code == 201
    body = created.json()
    assert body["name"] == "Light study"
    assert body["project_id"] == str(env.project_id)
    assert body["created_by"] == "alice"
    assert body["created_at"].endswith("Z")
    with env.app.state.session_factory() as session:
        assert session.get(Experiment, uuid.UUID(body["id"])).name == "Light study"

    assert env.client.get(url).json() == {"experiments": [body]}
    elsewhere = env.client.get(f"/api/projects/{other_project}/experiments")
    assert elsewhere.json() == {"experiments": []}


@pytest.mark.parametrize(
    "body",
    [{}, {"name": ""}, {"name": "   "}, {"name": "x" * 256}, {"name": "a\x00b"},
     {"name": 5}, {"name": "ok", "project_id": str(uuid.uuid4())}],
)
def test_invalid_experiments_are_rejected(env, body):
    response = env.client.post(f"/api/projects/{env.project_id}/experiments", json=body)
    assert response.status_code == 422


@pytest.mark.parametrize("path", ["files", "experiments"])
def test_lists_enforce_project_access(env, path):
    url = f"/api/projects/{env.project_id}/{path}"
    assert env.client.get(url, headers={"X-User-Id": "mallory"}).status_code == 403
    assert env.client.get(url, headers={"X-User-Id": ""}).status_code == 401
    assert env.client.get(f"/api/projects/{uuid.uuid4()}/{path}").status_code == 404


def test_outsider_cannot_create_experiment(env):
    url = f"/api/projects/{env.project_id}/experiments"
    response = env.client.post(
        url, json={"name": "x"}, headers={"X-User-Id": "mallory"}
    )
    assert response.status_code == 403
    assert env.client.get(url).json() == {"experiments": []}
