"""What all endpoints under /api/v1 have in common: field names, times and errors."""

import datetime as dt
from typing import Annotated

import pytest
from fastapi import HTTPException, UploadFile
from fastapi.testclient import TestClient
from pydantic import Field, field_validator

from app.api.dependencies import CurrentUserId, ProjectAccess
from app.api.v1.schemas import Schema, Timestamp
from app.project_brain.errors import ConflictError, InvalidError, NotFoundError

ORIGIN = "http://localhost:3000"


class Body(Schema):
    display_name: Annotated[str, Field(max_length=5)]
    row_count: int = 0

    @field_validator("row_count")
    @classmethod
    def _check(cls, value):
        if value < 0:
            raise ValueError("The number of rows is negative.")
        return value


class Answer(Schema):
    display_name: str
    created_at: Timestamp


@pytest.fixture
def v1(make_env):
    """The app with a few sample endpoints, as later features will add them."""
    env = make_env(cors_origins=[ORIGIN], max_request_size_bytes=1000)
    env.raises = None
    app = env.app

    @app.post("/api/v1/sample")
    def echo(body: Body) -> Answer:
        return Answer(
            display_name=body.display_name, created_at=dt.datetime(2026, 1, 31, 9, 30)
        )

    @app.get("/api/v1/raise")
    @app.get("/api/older/raise")
    def fail():
        raise env.raises

    @app.get("/api/v1/projects/{project_id}/sample")
    def project(project_id: ProjectAccess):
        return {}

    @app.get("/api/v1/me")
    def me(user_id: CurrentUserId):
        return {}

    @app.post("/api/v1/upload")
    def upload(file: UploadFile):
        return {}

    return env


def test_names_are_camel_case_and_times_are_utc(v1):
    response = v1.client.post("/api/v1/sample", json={"displayName": "Trial"})
    assert response.status_code == 200, response.text
    # The database returns times without a zone; a browser would read them as local.
    assert response.json() == {
        "displayName": "Trial", "createdAt": "2026-01-31T09:30:00.000Z",
    }  # fmt: skip


def test_times_in_other_zones_are_converted():
    zone = dt.timezone(dt.timedelta(hours=2))
    time = dt.datetime(2026, 1, 31, 1, 30, 0, 123456, zone)
    answer = Answer(display_name="x", created_at=time)
    assert answer.model_dump(mode="json")["created_at"] == "2026-01-30T23:30:00.123Z"


@pytest.mark.parametrize(
    "error, status, code, message",
    [
        (NotFoundError("run_not_found", "No run."), 404, "not_found", "No run."),
        (ConflictError("busy", "Busy."), 409, "invalid", "Busy."),
        (InvalidError("bad", "Bad."), 422, "invalid", "Bad."),
        (HTTPException(401), 401, "unauthenticated", "Sign-in is required."),
        (HTTPException(403, {"code": "x", "message": "No."}), 403, "forbidden", "No."),
        (HTTPException(429), 429, "unavailable", "The service did not respond. Try again."),
        (HTTPException(503), 503, "unavailable", "The service did not respond. Try again."),
        (HTTPException(500), 500, "unknown", "Something went wrong. Try again."),
        (RuntimeError("secret"), 500, "unknown", "Something went wrong. Try again."),
    ],
)
def test_every_error_has_one_code_and_message(v1, caplog, error, status, code, message):
    v1.raises = error
    response = v1.client.get("/api/v1/raise", headers={"Origin": ORIGIN})
    assert (response.status_code, response.json()) == (
        status, {"code": code, "message": message},
    )  # fmt: skip
    # Without this, a browser hides the answer from the frontend.
    assert response.headers["access-control-allow-origin"] == ORIGIN
    assert "secret" not in caplog.text


@pytest.mark.parametrize(
    "body, message",
    [
        ({}, "displayName: Field required"),
        ({"displayName": "secret"}, "displayName: String should have at most 5 characters"),
        ({"displayName": "a", "rowCount": -1}, "The number of rows is negative."),
        ({"displayName": "a", "colour": 1}, "colour: Extra inputs are not permitted"),
    ],
)
def test_invalid_input_gives_one_message(v1, body, message):
    response = v1.client.post("/api/v1/sample", json=body)
    assert response.status_code == 422
    assert response.json() == {"code": "invalid", "message": message}


def test_unreadable_json(v1):
    headers = {"Content-Type": "application/json"}
    response = v1.client.post("/api/v1/sample", content=b"{", headers=headers)
    assert response.json() == {
        "code": "invalid", "message": "The request is not valid.",
    }  # fmt: skip


def test_unknown_addresses_methods_and_ids(v1):
    for path in ("/api/v1", "/api/v1/none", "/api/v1/projects/not-an-id/sample"):
        response = v1.client.get(path)
        assert (response.status_code, response.json()["code"]) == (404, "not_found")
    response = v1.client.delete("/api/v1/sample")
    assert (response.status_code, response.json()["code"]) == (405, "unknown")
    assert response.headers["allow"] == "POST"


def test_access_checks_use_the_format(v1, make_env):
    url = f"/api/v1/projects/{v1.project_id}/sample"
    assert v1.client.get(url).status_code == 200
    assert v1.client.get(url, headers={"X-User-Id": "bob"}).json()["code"] == "forbidden"
    assert TestClient(v1.app).get("/api/v1/me").json()["code"] == "unauthenticated"


@pytest.mark.parametrize("chunked", [False, True])
def test_oversized_request(v1, chunked):
    body = (
        b'--X\r\nContent-Disposition: form-data; name="file"; filename="a.txt"\r\n\r\n'
        + b"a" * 5000
        + b"\r\n--X--\r\n"
    )
    pieces = (body[i : i + 500] for i in range(0, len(body), 500))
    response = v1.client.post(
        "/api/v1/upload",
        content=pieces if chunked else body,
        headers={"Content-Type": "multipart/form-data; boundary=X"},
    )
    assert response.status_code == 413
    assert response.json() == {"code": "invalid", "message": "The upload is too large."}


def test_browser_access(v1, env):
    allowed = v1.client.get("/api/v1/me", headers={"Origin": ORIGIN})
    assert allowed.headers["access-control-allow-origin"] == ORIGIN
    assert allowed.headers["access-control-expose-headers"] == "Content-Disposition"
    other = v1.client.get("/api/v1/me", headers={"Origin": "http://other.example"})
    assert "access-control-allow-origin" not in other.headers
    # Off unless an origin is configured.
    closed = env.client.get("/api/projects", headers={"Origin": ORIGIN})
    assert "access-control-allow-origin" not in closed.headers


def test_older_endpoints_keep_their_format(v1):
    v1.raises = ConflictError("busy", "Busy.")
    response = v1.client.get("/api/older/raise")
    assert (response.status_code, response.json()) == (
        409, {"detail": {"code": "busy", "message": "Busy."}},
    )  # fmt: skip
    assert v1.client.get("/api/none").json() == {"detail": "Not Found"}
    assert v1.client.get("/api/v10").json() == {"detail": "Not Found"}
    [problem] = v1.client.post("/api/projects", json={}).json()["detail"]
    assert problem == {
        "type": "missing", "loc": ["body", "name"], "msg": "Field required",
    }  # fmt: skip
    v1.raises = RuntimeError("secret")
    with pytest.raises(RuntimeError):
        v1.client.get("/api/older/raise")
    client = TestClient(v1.app, raise_server_exceptions=False)
    response = client.get("/api/older/raise")
    assert (response.status_code, response.text) == (500, "Internal Server Error")
