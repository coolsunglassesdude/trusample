import io
import json
import uuid
from types import SimpleNamespace

import databases
import pytest
from fastapi.testclient import TestClient
from openpyxl import Workbook
from sqlalchemy import select

from app.config import Settings
from app.database import connection
from app.database.models import Base, Project, ProjectFile, ProjectMember
from app.explanation.consent import CONSENT_VERSION
from app.ingestion import isolation, reader
from app.main import create_app

XLSX_MIME = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
CSV = b"plant_id,height_cm\r\nP1,12.5\r\nP2,\r\n"


def read_here(stream, request, rows=None):
    """What the separate process does, without starting one."""
    request = json.loads(json.dumps(request))
    return json.loads(json.dumps(reader.answer(stream, request, rows)))


@pytest.fixture(autouse=True)
def quick_reading(request):
    """Starting a process for every file would take minutes. See test_isolation.py."""
    if request.node.get_closest_marker("real_process"):
        yield
        return
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(isolation, "_run", read_here)
        yield


@pytest.fixture(scope="session", autouse=True)
def _no_databases_left():
    yield
    databases.drop_all()


@pytest.fixture
def make_env(tmp_path, monkeypatch):
    """Build an isolated app; keyword arguments override settings."""

    engines, borrowed = [], []
    # What production does is tested on either database. See test_database.py.
    monkeypatch.setattr(connection, "_IN_PRODUCTION", ("postgresql", "sqlite"))

    def borrow(folder):
        borrowed.append(databases.borrow(folder))
        return borrowed[-1]

    def build(**overrides):
        root = tmp_path / uuid.uuid4().hex
        if "database_url" not in overrides:
            overrides["database_url"] = borrow(root)
        settings = Settings(
            _env_file=None,
            **{
                "storage_dir": root / "originals",
                "environment": "development",
                "auth_mode": "dev_header",
                "legacy_api_enabled": True,
                **overrides,
            },
        )
        app = create_app(settings)
        engines.append(app.state.engine)
        Base.metadata.create_all(app.state.engine)

        project_id = uuid.uuid4()
        with app.state.session_factory() as session:
            session.add(Project(id=project_id, name="Plants"))
            session.flush()
            session.add(ProjectMember(project_id=project_id, user_id="alice"))
            session.commit()

        client = TestClient(app, headers={"X-User-Id": "alice"})

        def upload(*files, project=project_id, headers=None, **data):
            return client.post(
                f"/api/projects/{project}/files",
                files=[("files", f) for f in files],
                data=data,
                headers=headers,
            )

        def records():
            with app.state.session_factory() as session:
                return list(session.scalars(select(ProjectFile)))

        def stored_files():
            return [p for p in settings.storage_dir.rglob("*") if p.is_file()]

        def originals():
            """Without the prepared copies of datasets, see test_prepared_rows.py."""
            return [p for p in stored_files() if p.suffix not in (".rows", ".part")]

        return SimpleNamespace(
            app=app,
            client=client,
            settings=settings,
            project_id=project_id,
            upload=upload,
            records=records,
            stored_files=stored_files,
            originals=originals,
        )

    yield build
    for engine in engines:
        engine.dispose()
    for url in borrowed:
        databases.give_back(url)


def agree(client, **options):
    """Consent to AI explanations. Nothing is sent to Claude without it."""
    body = {"version": CONSENT_VERSION}
    response = client.put("/api/v1/ai-consent", json=body, **options)
    assert response.status_code == 200, response.text


@pytest.fixture
def env(make_env):
    return make_env()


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


@pytest.fixture(scope="session")
def xlsx_bytes():
    workbook = Workbook()
    workbook.active.title = "Heights"
    for row in (["plant_id", "height_cm"], ["P1", 12.5], ["P2", None]):
        workbook.active.append(row)
    buffer = io.BytesIO()
    workbook.save(buffer)
    return buffer.getvalue()
