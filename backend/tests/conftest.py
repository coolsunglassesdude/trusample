import io
import uuid
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient
from openpyxl import Workbook
from sqlalchemy import select

from app.config import Settings
from app.database.models import Base, Project, ProjectFile, ProjectMember
from app.main import create_app

XLSX_MIME = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
CSV = b"plant_id,height_cm\r\nP1,12.5\r\nP2,\r\n"


@pytest.fixture
def make_env(tmp_path):
    """Build an isolated app; keyword arguments override settings."""

    engines = []

    def build(**overrides):
        root = tmp_path / uuid.uuid4().hex
        settings = Settings(
            _env_file=None,
            **{
                "database_url": f"sqlite:///{(root / 'test.db').as_posix()}",
                "storage_dir": root / "originals",
                "auth_mode": "dev_header",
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

        return SimpleNamespace(
            app=app,
            client=client,
            settings=settings,
            project_id=project_id,
            upload=upload,
            records=records,
            stored_files=stored_files,
        )

    yield build
    for engine in engines:
        engine.dispose()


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
