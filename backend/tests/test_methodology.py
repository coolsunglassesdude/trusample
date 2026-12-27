import logging
import uuid
from concurrent.futures import ThreadPoolExecutor
from types import SimpleNamespace

import pytest
from conftest import CSV
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from app.database.models import (
    MethodologyStatus,
    MethodologyVersion,
    Project,
    ProjectMember,
    RequirementKind,
)
from app.project_brain.errors import InvalidError
from app.project_brain.requirements import check_value, conflicting_kinds

VALID = {
    "sample_size": {"count": 30, "group": None},
    "variable": {"name": "Plant height", "unit": "cm", "required": True},
    "measurement_interval": {
        "variable": "Plant height", "every": 24, "unit": "hour", "tolerance": 1
    },
    "duration": {"amount": 6, "unit": "week"},
    "group": {"name": "Control"},
    "expected_range": {"variable": "Height", "min": 0, "max": 200, "unit": "cm"},
}


@pytest.fixture
def lab(env):
    """An experiment, with small helpers for its methodology endpoints."""
    client = env.client

    def add_experiment(project_id=env.project_id):
        response = client.post(
            f"/api/projects/{project_id}/experiments", json={"name": "Light study"}
        )
        return f"/api/projects/{project_id}/experiments/{response.json()['id']}/methodology"

    def add_project():
        project_id = uuid.uuid4()
        with env.app.state.session_factory() as session:
            session.add(Project(id=project_id, name="Other"))
            session.flush()
            session.add(ProjectMember(project_id=project_id, user_id="alice"))
            session.commit()
        return project_id

    def upload(project_id=env.project_id, name="protocol.txt", content=b"Protocol"):
        response = env.upload((name, content, "text/plain"), project=project_id)
        return response.json()["accepted"][0]["id"]

    base = add_experiment()

    def add(kind="sample_size", value=None, version=1, **fields):
        return client.post(
            f"{base}/versions/{version}/requirements",
            json={"kind": kind, "value": value or VALID[kind], **fields},
        )

    return SimpleNamespace(
        env=env,
        client=client,
        base=base,
        add=add,
        add_experiment=add_experiment,
        add_project=add_project,
        upload=upload,
        draft=lambda: client.post(f"{base}/versions"),
        activate=lambda version=1: client.post(f"{base}/versions/{version}/activate"),
        get=lambda version: client.get(f"{base}/versions/{version}").json(),
        requirement=lambda id, version=1: f"{base}/versions/{version}/requirements/{id}",
    )


def assert_error(response, status, code):
    assert response.status_code == status, response.text
    assert response.json()["detail"]["code"] == code


# Requirement values


@pytest.mark.parametrize("kind", VALID)
def test_each_kind_is_stored(lab, kind):
    lab.draft()
    response = lab.add(kind)

    assert response.status_code == 201
    body = response.json()
    assert (body["kind"], body["value"]) == (kind, VALID[kind])
    assert body["origin"] == "manual"
    # A researcher's own entry counts as verified by them.
    assert (body["review_status"], body["reviewed_by"]) == ("verified", "alice")
    assert body["created_by"] == "alice"
    assert lab.get(1)["requirements"] == [body]


@pytest.mark.parametrize(
    "kind, value",
    [
        ("sample_size", {"count": 0}),
        ("sample_size", {"count": -5}),
        ("sample_size", {"count": 2.5}),
        ("sample_size", {"count": "30"}),
        ("sample_size", {"count": True}),
        ("sample_size", {"cuont": 30}),
        ("sample_size", {"count": 30, "extra": 1}),
        ("variable", {"unit": "cm"}),
        ("variable", {"name": "  "}),
        ("variable", {"name": "x", "required": "yes"}),
        ("variable", {"name": "a\x00b"}),
        ("measurement_interval", {"every": 0, "unit": "hour"}),
        ("measurement_interval", {"every": 24}),
        ("measurement_interval", {"every": 24, "unit": "fortnight"}),
        ("measurement_interval", {"every": 24, "unit": "hour", "tolerance": -1}),
        ("measurement_interval", {"variable": " ", "every": 24, "unit": "hour"}),
        ("measurement_interval", {"variable": 5, "every": 24, "unit": "hour"}),
        ("duration", {"amount": -1, "unit": "week"}),
        ("duration", {"amount": "6", "unit": "week"}),
        ("group", {"name": ""}),
        ("group", {"name": "x" * 256}),
        ("expected_range", {"variable": "Height"}),
        ("expected_range", {"variable": "Height", "min": 10, "max": 1}),
        ("expected_range", {"min": 0, "max": 1}),
    ],
)
def test_invalid_values_are_rejected(lab, kind, value):
    lab.draft()
    assert_error(lab.add(kind, value), 422, "invalid_requirement_value")
    assert lab.get(1)["requirements"] == []


def test_non_finite_numbers_are_rejected(lab):
    lab.draft()
    response = lab.client.post(
        f"{lab.base}/versions/1/requirements",
        content='{"kind": "duration", "value": {"amount": Infinity, "unit": "day"}}',
        headers={"Content-Type": "application/json"},
    )
    assert_error(response, 422, "invalid_requirement_value")


@pytest.mark.parametrize(
    "fields",
    [{"origin": "ai"}, {"review_status": "verified"}, {"source_page": 0},
     {"source_file_id": "nope"}],
)
def test_invalid_request_fields_are_rejected(lab, fields):
    lab.draft()
    assert lab.add(**fields).status_code == 422
    assert lab.add(kind="ocr", value={"a": 1}).status_code == 422
    assert lab.get(1)["requirements"] == []


# Source files


def test_source_reference_stays_on_the_exact_version(lab):
    first = lab.upload(content=b"Protocol v1")
    lab.draft()
    body = lab.add(source_file_id=first, source_page=3, source_section="2.1").json()
    assert body["source_file"] == {
        "id": first,
        "original_filename": "protocol.txt",
        "version": 1,
        "newer_version_available": False,
    }
    assert (body["source_page"], body["source_section"]) == (3, "2.1")

    second = lab.upload(content=b"Protocol v2")
    [requirement] = lab.get(1)["requirements"]
    assert second != first
    assert requirement["source_file"]["id"] == first
    assert requirement["source_file"]["version"] == 1
    assert requirement["source_file"]["newer_version_available"] is True


def test_newer_version_check_ignores_other_projects(lab):
    mine = lab.upload()
    other = lab.add_project()
    lab.upload(other)
    lab.upload(other)
    lab.draft()
    source = lab.add(source_file_id=mine).json()["source_file"]
    assert source["newer_version_available"] is False


def test_source_file_must_belong_to_the_project(lab):
    foreign = lab.upload(lab.add_project())
    lab.draft()
    own = lab.add().json()
    for file_id in (foreign, str(uuid.uuid4())):
        assert_error(lab.add(source_file_id=file_id), 422, "source_file_not_found")
        patched = lab.client.patch(
            lab.requirement(own["id"]), json={"source_file_id": file_id}
        )
        assert_error(patched, 422, "source_file_not_found")
    assert lab.get(1)["requirements"] == [own]


def test_page_section_and_extraction_need_a_source_file(lab):
    lab.draft()
    assert_error(lab.add(source_page=1), 422, "source_file_required")
    assert_error(lab.add(source_section="Methods"), 422, "source_file_required")
    assert_error(lab.add(origin="extracted"), 422, "source_file_required")


def test_original_file_is_untouched(lab):
    file_id = lab.upload(content=b"Protocol")
    lab.draft()
    requirement = lab.add(source_file_id=file_id).json()
    lab.activate()
    lab.draft()
    copied = lab.get(2)["requirements"][0]
    lab.client.delete(lab.requirement(copied["id"], version=2))

    assert requirement["source_file"]["id"] == file_id
    [stored] = lab.env.stored_files()
    assert stored.read_bytes() == b"Protocol"
    assert len(lab.env.records()) == 1


# Editing and review


def test_edit_changes_only_the_given_fields(lab):
    file_id = lab.upload()
    lab.draft()
    before = lab.add(source_file_id=file_id, source_page=3).json()

    response = lab.client.patch(
        lab.requirement(before["id"]), json={"value": {"count": 40}}
    )

    assert response.status_code == 200
    after = response.json()
    assert after["value"] == {"count": 40, "group": None}
    assert (after["source_page"], after["source_file"]) == (3, before["source_file"])
    assert lab.get(1)["requirements"] == [after]


def test_changing_the_source_file_clears_its_old_location(lab):
    first, second = lab.upload(name="a.txt"), lab.upload(name="b.txt")
    lab.draft()
    url = lab.requirement(
        lab.add(source_file_id=first, source_page=3, source_section="2").json()["id"]
    )
    moved = lab.client.patch(url, json={"source_file_id": second}).json()
    assert moved["source_file"]["id"] == second
    assert (moved["source_page"], moved["source_section"]) == (None, None)

    cleared = lab.client.patch(url, json={"source_file_id": None}).json()
    assert cleared["source_file"] is None


@pytest.mark.parametrize(
    "changes, code",
    [
        ({}, "no_changes"),
        ({"value": None}, "invalid_requirement_value"),
        ({"value": {"count": 0}}, "invalid_requirement_value"),
        ({"source_page": 2}, "source_file_required"),
    ],
)
def test_invalid_edits_change_nothing(lab, changes, code):
    lab.draft()
    before = lab.add().json()
    response = lab.client.patch(lab.requirement(before["id"]), json=changes)
    assert_error(response, 422, code)
    assert lab.get(1)["requirements"] == [before]


def test_kind_cannot_be_changed(lab):
    lab.draft()
    url = lab.requirement(lab.add().json()["id"])
    assert lab.client.patch(url, json={"kind": "group"}).status_code == 422


def test_extracted_requirement_is_reviewed_and_reset_by_edits(lab):
    file_id = lab.upload()
    lab.draft()
    body = lab.add(origin="extracted", source_file_id=file_id).json()
    assert (body["review_status"], body["reviewed_by"]) == ("suggested", None)
    url = lab.requirement(body["id"])

    for decision in ("verified", "rejected", "verified"):
        reviewed = lab.client.post(f"{url}/review", json={"decision": decision})
        assert reviewed.status_code == 200
        assert reviewed.json()["review_status"] == decision
        assert reviewed.json()["reviewed_by"] == "alice"
        assert reviewed.json()["reviewed_at"]

    edited = lab.client.patch(url, json={"value": {"count": 31}}).json()
    assert (edited["review_status"], edited["reviewed_by"]) == ("suggested", None)
    assert edited["reviewed_at"] is None


def test_review_accepts_only_final_decisions(lab):
    lab.draft()
    url = lab.requirement(lab.add().json()["id"])
    for decision in ("suggested", "maybe", None):
        response = lab.client.post(f"{url}/review", json={"decision": decision})
        assert response.status_code == 422


def test_delete_from_draft(lab):
    lab.draft()
    url = lab.requirement(lab.add().json()["id"])
    assert lab.client.delete(url).status_code == 204
    assert lab.get(1)["requirements"] == []
    assert_error(lab.client.delete(url), 404, "requirement_not_found")


# Versioning and activation


def test_full_version_lifecycle(lab):
    file_id = lab.upload()
    assert_error(lab.client.get(lab.base), 404, "no_active_methodology")

    draft = lab.draft()
    assert draft.status_code == 201
    assert (draft.json()["version"], draft.json()["status"]) == (1, "draft")
    assert draft.json()["requirements"] == []
    kept = lab.add(source_file_id=file_id, source_page=2).json()
    rejected = lab.add("group").json()
    lab.client.post(
        f"{lab.requirement(rejected['id'])}/review", json={"decision": "rejected"}
    )
    assert_error(lab.client.get(lab.base), 404, "no_active_methodology")

    activated = lab.activate()
    assert activated.status_code == 200
    assert activated.json()["status"] == "active"
    assert activated.json()["activated_by"] == "alice"
    assert len(activated.json()["requirements"]) == 2
    active = lab.client.get(lab.base).json()
    assert active["version"] == 1
    assert active["requirements"] == [kept]  # verified only

    second = lab.draft().json()
    assert second["version"] == 2
    [copy] = second["requirements"]
    assert copy["id"] != kept["id"]
    assert {**copy, "id": None} == {**kept, "id": None}
    lab.client.patch(lab.requirement(copy["id"], 2), json={"value": {"count": 50}})

    # The active version is unaffected until the new draft is activated.
    assert lab.client.get(lab.base).json() == active
    assert lab.activate(2).status_code == 200
    assert lab.client.get(lab.base).json()["requirements"][0]["value"]["count"] == 50
    assert lab.get(1)["status"] == "archived"
    assert lab.get(1)["requirements"][0] == kept

    versions = lab.client.get(f"{lab.base}/versions").json()["versions"]
    assert [(v["version"], v["status"]) for v in versions] == [
        (2, "active"),
        (1, "archived"),
    ]


@pytest.mark.parametrize("archived", [False, True])
def test_active_and_archived_versions_cannot_change(lab, archived):
    lab.draft()
    url = lab.requirement(lab.add().json()["id"])
    lab.activate()
    if archived:
        lab.draft()
        lab.activate(2)
    before = lab.get(1)

    for response in (
        lab.add("group"),
        lab.client.patch(url, json={"value": {"count": 1}}),
        lab.client.delete(url),
        lab.client.post(f"{url}/review", json={"decision": "rejected"}),
        lab.activate(1),
    ):
        assert_error(response, 409, "version_not_editable")
    assert lab.get(1) == before


def test_only_one_draft_at_a_time(lab):
    lab.draft()
    assert_error(lab.draft(), 409, "draft_exists")
    assert len(lab.client.get(f"{lab.base}/versions").json()["versions"]) == 1


def test_activation_requires_review_and_content(lab):
    file_id = lab.upload()
    lab.draft()
    assert_error(lab.activate(), 409, "no_verified_requirements")
    lab.add()
    suggested = lab.add("group", origin="extracted", source_file_id=file_id).json()
    assert_error(lab.activate(), 409, "unreviewed_requirements")
    assert lab.get(1)["status"] == "draft"
    lab.client.post(
        f"{lab.requirement(suggested['id'])}/review", json={"decision": "rejected"}
    )
    assert lab.activate().status_code == 200


@pytest.mark.parametrize(
    "kind, first, second, conflict",
    [
        ("sample_size", {"count": 30}, {"count": 40}, True),
        ("sample_size", {"count": 30}, {"count": 10, "group": "Control"}, False),
        ("variable", {"name": "Height"}, {"name": "height", "unit": "mm"}, True),
        ("variable", {"name": "Height"}, {"name": "Light"}, False),
        ("duration", {"amount": 6, "unit": "week"}, {"amount": 5, "unit": "week"}, True),
        ("group", {"name": "Control"}, {"name": "Treated"}, False),
        # Height daily and soil weekly is fine; two answers for height is not.
        (
            "measurement_interval",
            {"variable": "Height", "every": 1, "unit": "day"},
            {"variable": "Soil pH", "every": 1, "unit": "week"},
            False,
        ),
        (
            "measurement_interval",
            {"variable": "Height", "every": 1, "unit": "day"},
            {"variable": "height", "every": 1, "unit": "week"},
            True,
        ),
        # A general default plus an exception.
        (
            "measurement_interval",
            {"every": 1, "unit": "day"},
            {"variable": "Soil pH", "every": 1, "unit": "week"},
            False,
        ),
        (
            "measurement_interval",
            {"every": 1, "unit": "day"},
            {"every": 1, "unit": "week"},
            True,
        ),
    ],
)
def test_conflicting_requirements_block_activation(lab, kind, first, second, conflict):
    lab.draft()
    lab.add(kind, first)
    lab.add(kind, second)
    if conflict:
        assert_error(lab.activate(), 409, "conflicting_requirements")
        assert lab.get(1)["status"] == "draft"
    else:
        assert lab.activate().status_code == 200


def test_failed_activation_keeps_the_previous_version_active(lab, monkeypatch):
    lab.draft()
    lab.add()
    lab.activate()
    lab.draft()
    session_class = lab.env.app.state.session_factory.class_

    def fail(_self):
        raise RuntimeError("database lost")

    # Fails after the old version was archived but before anything is committed.
    monkeypatch.setattr(session_class, "commit", fail)
    with pytest.raises(RuntimeError):
        lab.activate(2)
    monkeypatch.undo()

    assert lab.client.get(lab.base).json()["version"] == 1
    assert lab.get(2)["status"] == "draft"


@pytest.mark.parametrize("status", [MethodologyStatus.ACTIVE, MethodologyStatus.DRAFT])
def test_database_itself_allows_one_active_and_one_draft(lab, status):
    experiment_id = uuid.UUID(lab.draft().json()["experiment_id"])
    with lab.env.app.state.session_factory() as session:
        session.scalars(select(MethodologyVersion)).one().status = status
        session.commit()
        session.add(
            MethodologyVersion(
                experiment_id=experiment_id, version=2, status=status, created_by="x"
            )
        )
        with pytest.raises(IntegrityError):
            session.commit()


@pytest.mark.parametrize("_round", range(5))
def test_simultaneous_requests_stay_consistent(lab, _round):
    with ThreadPoolExecutor(4) as pool:
        drafts = list(pool.map(lambda _: lab.draft().status_code, range(4)))
        assert sorted(drafts) == [201, 409, 409, 409]
        lab.add()

        # Edits racing with activation either land before it or are refused.
        jobs = [
            pool.submit(lab.add, "group", {"name": f"G{n}"}) for n in range(3)
        ] + [pool.submit(lab.activate)]
        *adds, activation = [job.result() for job in jobs]
    assert activation.status_code == 200
    accepted = [r.json()["id"] for r in adds if r.status_code == 201]
    assert all(r.status_code in (201, 409) for r in adds)
    in_active = {r["id"] for r in activation.json()["requirements"]}
    assert set(accepted) <= in_active
    assert lab.get(1)["requirements"] == activation.json()["requirements"]


# Isolation


def test_methodology_is_isolated_between_projects_and_experiments(lab):
    lab.draft()
    requirement_id = lab.add().json()["id"]
    suffix = lab.base.split("/experiments/")[1]
    through_other_project = f"/api/projects/{lab.add_project()}/experiments/{suffix}"
    get, post = lab.client.get, lab.client.post

    for response in (
        get(through_other_project),
        get(f"{through_other_project}/versions"),
        post(f"{through_other_project}/versions"),
        get(f"{through_other_project}/versions/1"),
        post(f"{through_other_project}/versions/1/activate"),
    ):
        assert_error(response, 404, "experiment_not_found")

    # A requirement cannot be reached through a different experiment.
    sibling = lab.add_experiment()
    post(f"{sibling}/versions")
    url = f"{sibling}/versions/1/requirements/{requirement_id}"
    changed = lab.client.patch(url, json={"value": {"count": 1}})
    assert_error(changed, 404, "requirement_not_found")
    assert_error(lab.client.delete(url), 404, "requirement_not_found")
    assert_error(get(f"{sibling}/versions/2"), 404, "methodology_version_not_found")
    assert lab.get(1)["requirements"][0]["value"]["count"] == 30


def test_every_methodology_route_enforces_project_access(lab):
    lab.draft()
    url = lab.requirement(lab.add().json()["id"])
    versions = f"{lab.base}/versions"
    calls = [
        ("GET", lab.base, None),
        ("GET", versions, None),
        ("POST", versions, None),
        ("GET", f"{versions}/1", None),
        ("POST", f"{versions}/1/requirements", {"kind": "group", "value": {"name": "x"}}),
        ("PATCH", url, {"value": {"count": 1}}),
        ("DELETE", url, None),
        ("POST", f"{url}/review", {"decision": "rejected"}),
        ("POST", f"{versions}/1/activate", None),
    ]
    before = lab.get(1)
    for method, path, body in calls:
        for user, status in (("mallory", 403), ("", 401)):
            response = lab.client.request(
                method, path, json=body, headers={"X-User-Id": user}
            )
            assert response.status_code == status, (method, path)
    assert lab.get(1) == before


def test_intervals_saved_before_variables_existed_still_work():
    interval = RequirementKind.MEASUREMENT_INTERVAL
    old = {"every": 24.0, "unit": "hour", "tolerance": None}
    assert check_value(interval, old) == {**old, "variable": None}
    assert conflicting_kinds([(interval, old), (interval, old)]) == [interval]
    named = {**old, "variable": "Height"}
    assert conflicting_kinds([(interval, old), (interval, named)]) == []


def test_values_that_are_not_objects_are_rejected():
    with pytest.raises(InvalidError):
        check_value(RequirementKind.SAMPLE_SIZE, ["not", "a", "dict"])


def test_logs_do_not_reveal_methodology(lab, caplog):
    caplog.set_level(logging.DEBUG, logger="app")
    lab.draft()
    lab.add("group", {"name": "secret compound"})
    lab.activate()
    assert "Activated" in caplog.text
    assert "secret compound" not in caplog.text
