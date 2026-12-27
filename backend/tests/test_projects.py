import uuid

import pytest


def test_create_list_and_open(env):
    created = env.client.post("/api/projects", json={"name": "  Light study "})
    assert created.status_code == 201, created.text
    project = created.json()
    assert project["name"] == "Light study"

    body = env.client.get("/api/projects").json()
    assert body["total"] == 2  # with the one that every test starts with
    assert body["projects"][0] == project
    brain = env.client.get(f"/api/projects/{project['id']}/brain")
    assert brain.json()["project"] == project
    page = env.client.get("/api/projects", params={"limit": 1, "offset": 1}).json()
    assert [p["name"] for p in page["projects"]] == ["Plants"]


def test_projects_are_private_to_their_members(env):
    bob = {"X-User-Id": "bob"}
    assert env.client.get("/api/projects", headers=bob).json() == {
        "projects": [], "total": 0,
    }  # fmt: skip
    project = env.client.post("/api/projects", json={"name": "B"}, headers=bob).json()
    assert env.client.get("/api/projects").json()["total"] == 1
    url = f"/api/projects/{project['id']}/brain"
    assert env.client.get(url).status_code == 403
    assert env.client.get(url, headers=bob).status_code == 200


@pytest.mark.parametrize(
    "body", [{}, {"name": " "}, {"name": "a" * 256}, {"name": "a", "id": str(uuid.uuid4())}]
)
def test_invalid_projects(env, body):
    assert env.client.post("/api/projects", json=body).status_code == 422


def test_locked_until_sign_in_is_set_up(make_env):
    client = make_env(auth_mode="disabled").client
    assert client.get("/api/projects").status_code == 503
    assert client.post("/api/projects", json={"name": "A"}).status_code == 503
