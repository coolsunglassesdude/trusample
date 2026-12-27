import json
import logging
import uuid
from types import SimpleNamespace

import pytest
from conftest import CSV
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from app.database.models import ProjectFile, ResearchItem, utc_now
from app.project_brain.research import MAX_CONTENT_LENGTH

NOTE = {"kind": "note", "title": "Observation", "content": "Lamp 3 was replaced."}


@pytest.fixture
def brain(env):
    client = env.client
    base = f"/api/projects/{env.project_id}"

    def upload(content=CSV, project=env.project_id, name="pilot.csv"):
        response = env.upload((name, content, "text/csv"), project=project)
        return response.json()["accepted"][0]["id"]

    def experiment(project=env.project_id, name="Light study"):
        url = f"/api/projects/{project}/experiments"
        return client.post(url, json={"name": name}).json()["id"]

    def add(**fields):
        return client.post(f"{base}/research", json={**NOTE, **fields})

    def add_file(file_id, **fields):
        body = {"kind": "research_data", "title": "Pilot", "file_id": file_id, **fields}
        return client.post(f"{base}/research", json=body)

    return SimpleNamespace(
        env=env,
        client=client,
        base=base,
        research=f"{base}/research",
        upload=upload,
        experiment=experiment,
        add=add,
        add_file=add_file,
        get=lambda id: client.get(f"{base}/research/{id}").json(),
        patch=lambda id, body: client.patch(f"{base}/research/{id}", json=body),
        overview=lambda: client.get(f"{base}/brain").json(),
    )


def assert_error(response, status, code):
    assert response.status_code == status, response.text
    assert response.json()["detail"]["code"] == code


# Creating and reading


@pytest.mark.parametrize("kind", ["note", "background", "document", "research_data"])
def test_create_and_retrieve_text(brain, kind):
    experiment_id = brain.experiment()
    text = "  Line one\n\tΔT = 2 °C 🌱\n"
    response = brain.add(kind=kind, content=text, experiment_id=experiment_id)

    assert response.status_code == 201
    body = response.json()
    assert body["project_id"] == str(brain.env.project_id)
    assert body["experiment_id"] == experiment_id
    assert (body["kind"], body["title"]) == (kind, "Observation")
    assert body["content"] == text  # kept exactly as written
    assert body["file"] is None
    assert body["created_by"] == "alice"
    assert body["created_at"] == body["updated_at"]
    assert body["created_at"].endswith("Z")
    assert brain.get(body["id"]) == body


@pytest.mark.parametrize("kind", ["note", "background", "document", "research_data"])
def test_create_file_reference(brain, kind):
    file_id = brain.upload()
    response = brain.add_file(file_id, kind=kind)

    assert response.status_code == 201
    body = response.json()
    assert body["content"] is None and body["content_preview"] is None
    assert body["file"] == {
        "id": file_id,
        "original_filename": "pilot.csv",
        "version": 1,
        "newer_version_available": False,
    }
    assert brain.get(body["id"]) == body
    with brain.env.app.state.session_factory() as session:
        item = session.scalars(select(ResearchItem)).one()
        assert (str(item.file_id), item.file_version) == (file_id, 1)
    assert "storage" not in response.text


def test_text_and_file_together_or_neither_are_rejected(brain):
    file_id = brain.upload()
    assert_error(brain.add(file_id=file_id), 422, "text_or_file_required")
    assert_error(brain.add(content=None), 422, "text_or_file_required")
    assert brain.client.get(brain.research).json() == {"items": [], "total": 0}


@pytest.mark.parametrize(
    "content", ["", " \n\t ", "a\x00b", "x" * (MAX_CONTENT_LENGTH + 1)]
)
def test_unusable_text_is_rejected(brain, content):
    item_id = brain.add().json()["id"]
    assert_error(brain.add(content=content), 422, "invalid_content")
    assert_error(brain.patch(item_id, {"content": content}), 422, "invalid_content")
    assert brain.get(item_id)["content"] == NOTE["content"]


@pytest.mark.parametrize("field", ["title", "content", "unknown \ud800 field"])
def test_malformed_unicode_is_rejected_cleanly(brain, field):
    # Sent as raw JSON because the test client refuses to encode it.
    response = brain.client.post(
        brain.research,
        content=json.dumps({**NOTE, field: "a\ud800b"}),
        headers={"Content-Type": "application/json"},
    )
    assert response.status_code == 422
    assert response.json()["detail"]


def test_longest_text_is_accepted(brain):
    assert brain.add(content="x" * MAX_CONTENT_LENGTH).status_code == 201


@pytest.mark.parametrize(
    "fields",
    [{"kind": "summary"}, {"kind": None}, {"title": " "}, {"title": None},
     {"title": "x" * 256}, {"title": "a\nb"}, {"content": 5}, {"file_id": "nope"},
     {"created_by": "bob"}, {"file_version": 2}],
)
def test_invalid_fields_are_rejected(brain, fields):
    item = brain.add().json()
    assert brain.add(**fields).status_code == 422
    assert brain.patch(item["id"], fields).status_code == 422
    assert brain.get(item["id"]) == item


def test_list_is_paged_newest_first_with_previews(brain):
    long_text = "é" * 500
    brain.add(title="1", content=long_text)
    brain.add_file(brain.upload(), title="2")
    brain.add(title="3")

    first = brain.client.get(brain.research, params={"limit": 2}).json()
    second = brain.client.get(brain.research, params={"limit": 2, "offset": 2}).json()

    assert (first["total"], second["total"]) == (3, 3)
    items = first["items"] + second["items"]
    assert [i["title"] for i in items] == ["3", "2", "1"]
    assert all("content" not in i for i in items)
    assert [i["content_preview"] for i in items] == [
        NOTE["content"], None, long_text[:200]
    ]
    assert items[1]["file"]["original_filename"] == "pilot.csv"
    assert brain.client.get(brain.research, params={"limit": 201}).status_code == 422


# File references


def test_reference_never_moves_to_a_newer_file_version(brain):
    first = brain.upload()
    item_id = brain.add_file(first).json()["id"]
    second = brain.upload(CSV + b"P3,1\r\n")

    file = brain.get(item_id)["file"]
    assert (file["id"], file["version"]) == (first, 1)
    assert file["newer_version_available"] is True

    # Moving is possible, but only when asked for.
    file = brain.patch(item_id, {"file_id": second}).json()["file"]
    assert (file["id"], file["version"]) == (second, 2)
    assert file["newer_version_available"] is False
    with brain.env.app.state.session_factory() as session:
        assert session.scalars(select(ResearchItem)).one().file_version == 2


def test_file_must_belong_to_the_project(brain, other_project):
    foreign = brain.upload(project=other_project)
    own = brain.add_file(brain.upload()).json()
    for file_id in (foreign, str(uuid.uuid4())):
        assert_error(brain.add_file(file_id), 422, "file_not_found")
        assert_error(brain.patch(own["id"], {"file_id": file_id}), 422, "file_not_found")
    assert brain.get(own["id"]) == own


def test_experiment_must_belong_to_the_project(brain, other_project):
    foreign = brain.experiment(other_project)
    own = brain.add().json()
    for experiment_id in (foreign, str(uuid.uuid4())):
        response = brain.add(experiment_id=experiment_id)
        assert_error(response, 422, "experiment_not_found")
        response = brain.patch(own["id"], {"experiment_id": experiment_id})
        assert_error(response, 422, "experiment_not_found")
    assert brain.get(own["id"]) == own


# Updating


def test_update_changes_only_the_given_fields(brain):
    before = brain.add().json()
    experiment_id = brain.experiment()
    response = brain.patch(
        before["id"], {"title": "Renamed", "experiment_id": experiment_id}
    )

    assert response.status_code == 200
    after = response.json()
    assert after["updated_at"] > before["updated_at"]
    assert after == {
        **before,
        "title": "Renamed",
        "experiment_id": experiment_id,
        "updated_at": after["updated_at"],
    }
    assert brain.get(before["id"]) == after
    cleared = brain.patch(before["id"], {"experiment_id": None}).json()
    assert cleared["experiment_id"] is None


def test_swapping_text_and_file_must_be_explicit(brain):
    file_id = brain.upload()
    item = brain.add().json()

    # Would leave both, or neither.
    for changes in ({"file_id": file_id}, {"content": None}):
        response = brain.patch(item["id"], changes)
        assert_error(response, 422, "text_or_file_required")
    assert brain.get(item["id"]) == item

    as_file = brain.patch(item["id"], {"content": None, "file_id": file_id}).json()
    assert (as_file["content"], as_file["file"]["id"]) == (None, file_id)
    as_text = brain.patch(item["id"], {"content": "Back", "file_id": None}).json()
    assert (as_text["content"], as_text["file"]) == ("Back", None)


def test_empty_update_is_rejected(brain):
    assert_error(brain.patch(brain.add().json()["id"], {}), 422, "no_changes")


@pytest.mark.parametrize("both", [True, False])
def test_database_itself_requires_text_or_file(brain, both):
    file_id = uuid.UUID(brain.upload())
    source = {"content": "x", "file_id": file_id, "file_version": 1} if both else {}
    with brain.env.app.state.session_factory() as session:
        session.add(
            ResearchItem(
                project_id=brain.env.project_id,
                kind="note",
                title="t",
                created_by="alice",
                created_at=utc_now(),
                updated_at=utc_now(),
                **source,
            )
        )
        with pytest.raises(IntegrityError):
            session.commit()


# Deleting


def test_deleting_an_item_keeps_the_original_file(brain):
    file_id = brain.upload()
    item_id = brain.add_file(file_id).json()["id"]
    other = brain.add_file(file_id).json()

    assert brain.client.delete(f"{brain.research}/{item_id}").status_code == 204
    response = brain.client.get(f"{brain.research}/{item_id}")
    assert_error(response, 404, "research_item_not_found")
    again = brain.client.delete(f"{brain.research}/{item_id}")
    assert_error(again, 404, "research_item_not_found")

    assert brain.get(other["id"]) == other
    with brain.env.app.state.session_factory() as session:
        assert str(session.scalars(select(ProjectFile)).one().id) == file_id
    [stored] = brain.env.stored_files()
    assert stored.read_bytes() == CSV


# Overview


def test_overview_of_an_empty_project(brain):
    body = brain.overview()
    assert body["project"]["id"] == str(brain.env.project_id)
    assert body["project"]["name"] == "Plants"
    assert body["experiments"] == []
    assert body["research"] == {"items": [], "total": 0}


def test_overview_shows_only_active_verified_methodology(brain, other_project):
    active, draft_only, bare = (brain.experiment(name=n) for n in ("A", "B", "C"))
    file_id = brain.upload()

    def methodology(experiment_id):
        return f"{brain.base}/experiments/{experiment_id}/methodology"

    def add(experiment_id, kind, value, version=1, **fields):
        url = f"{methodology(experiment_id)}/versions/{version}/requirements"
        body = {"kind": kind, "value": value, **fields}
        return brain.client.post(url, json=body).json()["id"]

    brain.client.post(f"{methodology(active)}/versions")
    add(active, "sample_size", {"count": 30}, source_file_id=file_id)
    rejected = add(active, "group", {"name": "Rejected"})
    brain.client.post(
        f"{methodology(active)}/versions/1/requirements/{rejected}/review",
        json={"decision": "rejected"},
    )
    brain.client.post(f"{methodology(active)}/versions/1/activate")
    # A newer draft must not leak into the overview.
    brain.client.post(f"{methodology(active)}/versions")
    add(active, "group", {"name": "Draft"}, version=2)
    brain.client.post(f"{methodology(draft_only)}/versions")
    add(draft_only, "sample_size", {"count": 5})
    # Nor may another project.
    brain.experiment(other_project, name="Foreign")

    item = brain.add_file(file_id).json()
    body = brain.overview()

    assert [e["name"] for e in body["experiments"]] == ["A", "B", "C"]
    first, second, third = body["experiments"]
    assert first["active_methodology"] == brain.client.get(methodology(active)).json()
    assert first["active_methodology"]["version"] == 1
    [requirement] = first["active_methodology"]["requirements"]
    assert requirement["value"]["count"] == 30
    assert requirement["source_file"]["id"] == file_id
    assert second["active_methodology"] is None
    assert third["active_methodology"] is None
    item.pop("content")
    assert body["research"] == {"items": [item], "total": 1}


def test_overview_keeps_each_experiments_methodology_apart(brain):
    for count in (10, 20):
        url = f"{brain.base}/experiments/{brain.experiment(name=str(count))}/methodology"
        brain.client.post(f"{url}/versions")
        brain.client.post(
            f"{url}/versions/1/requirements",
            json={"kind": "sample_size", "value": {"count": count}},
        )
        brain.client.post(f"{url}/versions/1/activate")
    counts = {
        e["name"]: [r["value"]["count"] for r in e["active_methodology"]["requirements"]]
        for e in brain.overview()["experiments"]
    }
    assert counts == {"10": [10], "20": [20]}


def test_overview_limits_research_but_reports_the_total(brain):
    for number in range(51):
        brain.add(title=str(number))
    research = brain.overview()["research"]
    assert (len(research["items"]), research["total"]) == (50, 51)
    assert research["items"][0]["title"] == "50"


# Isolation


def test_items_cannot_be_reached_through_another_project(brain, other_project):
    item = brain.add().json()
    elsewhere = f"/api/projects/{other_project}/research"
    url = f"{elsewhere}/{item['id']}"
    for response in (
        brain.client.get(url),
        brain.client.patch(url, json={"title": "x"}),
        brain.client.delete(url),
    ):
        assert_error(response, 404, "research_item_not_found")
    assert brain.client.get(elsewhere).json() == {"items": [], "total": 0}
    overview = brain.client.get(f"/api/projects/{other_project}/brain").json()
    assert overview["research"]["total"] == 0
    assert brain.get(item["id"]) == item


def test_every_route_enforces_project_access(brain):
    item = brain.add().json()
    url = f"{brain.research}/{item['id']}"
    for method, path, body in [
        ("POST", brain.research, NOTE),
        ("GET", brain.research, None),
        ("GET", url, None),
        ("PATCH", url, {"title": "x"}),
        ("DELETE", url, None),
        ("GET", f"{brain.base}/brain", None),
    ]:
        for user, status in (("mallory", 403), ("", 401)):
            response = brain.client.request(
                method, path, json=body, headers={"X-User-Id": user}
            )
            assert response.status_code == status, (method, path)
        missing = path.replace(str(brain.env.project_id), str(uuid.uuid4()))
        assert_error(brain.client.request(method, missing, json=body), 404, "project_not_found")
    assert brain.get(item["id"]) == item


def test_logs_do_not_reveal_research(brain, caplog):
    caplog.set_level(logging.DEBUG, logger="app")
    item = brain.add(title="secret title", content="secret finding").json()
    brain.client.delete(f"{brain.research}/{item['id']}")
    assert "Research item deleted" in caplog.text
    assert "secret" not in caplog.text
