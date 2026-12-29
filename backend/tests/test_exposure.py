"""What a server shows to anyone who can reach it: which endpoints, and their description."""

import re
import uuid
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from app.config import Settings
from app.main import create_app

DOCS = ["/docs", "/docs/oauth2-redirect", "/redoc", "/openapi.json"]
PUBLIC = {
    "environment": "production",
    "auth_mode": "accounts",
    "api_url": "https://api.example.org",
    "frontend_url": "https://app.example.org",
    "cors_origins": ["https://app.example.org"],
}
# A real server whose addresses were never changed from the defaults.
LOCAL_PRODUCTION = {"environment": "production", "auth_mode": "accounts"}
OFF = {"legacy_api_enabled": False}  # as it is by default, but not in the other tests


def endpoints(env):
    """Every method and path of the API. The schema can be made without serving it."""
    paths = env.app.openapi()["paths"]
    return {
        (method.upper(), path) for path, methods in paths.items() for method in methods
    }


def is_v1(endpoint):
    return endpoint[1].startswith("/api/v1/")


def address_of(path, env):
    def value(match):
        return str(env.project_id if match[1] == "project_id" else uuid.uuid4())

    return re.sub(r"\{(\w+)\}", value, path)


def assert_safe(settings):
    assert settings.environment == "production"
    assert settings.auth_mode == "accounts"
    assert settings.email_mode == "disabled"
    assert settings.legacy_api_enabled is False
    assert settings.api_docs_enabled is False


def test_the_defaults_and_the_example_are_safe():
    assert_safe(Settings(_env_file=None))
    assert_safe(Settings(_env_file=Path(__file__).parents[1] / ".env.example"))


# The first endpoints


def test_the_first_endpoints_can_be_turned_on(make_env):
    env = make_env(legacy_api_enabled=True)
    assert env.client.get("/api/projects").status_code == 200
    assert env.client.get(f"/api/projects/{env.project_id}/files").status_code == 200


@pytest.mark.parametrize("options", [OFF, OFF | LOCAL_PRODUCTION, OFF | PUBLIC])
def test_without_the_first_endpoints_none_of_them_answers(make_env, options):
    older = {e for e in endpoints(make_env()) if not is_v1(e)}
    assert len(older) > 30
    assert {path.split("/{")[0] for _, path in older} == {"/api/projects"}

    env = make_env(**options)
    for method, path in older:
        answer = env.client.request(method, address_of(path, env))
        assert answer.status_code == 404, (method, path)
        assert answer.json() == {"detail": "Not Found"}, (method, path)


def test_the_frontends_endpoints_do_not_depend_on_the_first_ones(make_env):
    env = make_env(**OFF)
    assert endpoints(env) == {e for e in endpoints(make_env()) if is_v1(e)}

    [project] = env.client.get("/api/v1/projects").json()
    assert project["id"] == str(env.project_id)
    assert env.client.get("/api/v1/dashboard").status_code == 200
    base = f"/api/v1/projects/{env.project_id}"
    body = {"name": "Greenhouse", "description": ""}
    experiment = env.client.post(f"{base}/experiments", json=body).json()
    files = {"file": ("a.csv", b"a,b\n1,2\n", "text/csv")}
    form = {"name": "Heights", "experimentId": experiment["id"]}
    answer = env.client.post(f"{base}/datasets", files=files, data=form)
    assert answer.status_code < 300, answer.text
    assert len(env.client.get(f"{base}/datasets").json()) == 1
    assert env.client.get("/account/verify-email").status_code == 200


def test_a_public_server_still_asks_for_a_session(make_env):
    env = make_env(**OFF, **PUBLIC)
    client = TestClient(env.app, base_url=PUBLIC["api_url"])
    for headers in ({}, {"X-User-Id": "alice"}):
        answer = client.get("/api/v1/projects", headers=headers)
        assert (answer.status_code, answer.json()["code"]) == (401, "unauthenticated")


# The description of the API


@pytest.mark.parametrize("path", DOCS)
def test_the_docs_are_only_there_when_turned_on(make_env, path):
    assert make_env(api_docs_enabled=True).client.get(path).status_code == 200
    assert make_env().client.get(path).status_code == 404
    for options in (PUBLIC, LOCAL_PRODUCTION):
        assert make_env(**OFF, **options).client.get(path).status_code == 404


def test_the_docs_leave_out_endpoints_that_are_off(make_env):
    env = make_env(**OFF, api_docs_enabled=True)
    paths = env.client.get("/openapi.json").json()["paths"]
    assert paths and all(path.startswith("/api/v1/") for path in paths)


# Development options can't be left on by mistake. They are set here as on a real server, by
# environment variables.

DEVELOPMENT_ONLY = [
    ("AUTH_MODE", "dev_header"),
    ("EMAIL_MODE", "log"),
    ("LEGACY_API_ENABLED", "true"),
    ("API_DOCS_ENABLED", "true"),
]


@pytest.fixture
def configure(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)  # away from the developer's own .env

    def set_all(**values):
        for name, value in values.items():
            monkeypatch.setenv(f"TRUSAMPLE_{name}", value)

    return set_all


@pytest.mark.parametrize("name, value", DEVELOPMENT_ONLY)
@pytest.mark.parametrize("environment", [{}, {"ENVIRONMENT": "production"}])
def test_production_refuses_them_even_on_localhost(configure, environment, name, value):
    configure(**environment)
    settings = Settings(_env_file=None)
    assert "localhost" in settings.api_url and "localhost" in settings.frontend_url
    configure(**{name: value})
    problem = f"{name.lower()}={value} .* TRUSAMPLE_ENVIRONMENT=development"
    with pytest.raises(ValidationError, match=problem):
        Settings(_env_file=None)
    with pytest.raises(ValidationError, match=problem):
        create_app()  # as uvicorn starts it


@pytest.mark.parametrize("name, value", DEVELOPMENT_ONLY)
@pytest.mark.parametrize(
    "addresses",
    [
        {"API_URL": "https://api.example.org"},
        {"FRONTEND_URL": "https://app.example.org"},
        {"CORS_ORIGINS": '["https://app.example.org"]'},
    ],
)
def test_development_allows_them_on_this_computer_only(configure, addresses, name, value):
    configure(ENVIRONMENT="development", **{name: value})
    Settings(_env_file=None)
    configure(**addresses)
    with pytest.raises(ValidationError, match=f"{name.lower()}={value} .* this computer"):
        Settings(_env_file=None)


@pytest.mark.parametrize("value", ["prod", "Development", "dev", "test", ""])
def test_an_unknown_environment_is_refused(configure, value):
    configure(ENVIRONMENT=value)
    with pytest.raises(ValidationError, match="'production' or 'development'"):
        Settings(_env_file=None)
