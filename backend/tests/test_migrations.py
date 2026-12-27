import uuid
from pathlib import Path

import pytest
from alembic import command
from alembic.autogenerate import compare_metadata
from alembic.config import Config
from alembic.migration import MigrationContext
from sqlalchemy import insert, inspect, select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.database.connection import create_db_engine
from app.database.models import Base, Project, ProjectFile, SourceType


def test_migrations_match_models_and_reverse(tmp_path, monkeypatch):
    url = f"sqlite:///{(tmp_path / 'migrated.db').as_posix()}"
    monkeypatch.setenv("TRUSAMPLE_DATABASE_URL", url)
    config = Config(str(Path(__file__).parents[1] / "alembic.ini"))

    command.upgrade(config, "head")
    engine = create_db_engine(url)
    with engine.connect() as connection:
        context = MigrationContext.configure(connection)
        assert compare_metadata(context, Base.metadata) == []

    command.downgrade(config, "base")
    assert inspect(engine).get_table_names() == ["alembic_version"]
    engine.dispose()


def _add_old_project(session):
    """Add a project as it was first stored, without the columns added since."""
    project_id = uuid.uuid4()
    session.execute(
        text(
            "INSERT INTO projects (id, name, created_at)"
            " VALUES (:id, 'Existing', '2026-01-02 03:04:05.000000')"
        ),
        {"id": project_id.hex},
    )
    return project_id


def test_upgrade_keeps_existing_files(tmp_path, monkeypatch):
    url = f"sqlite:///{(tmp_path / 'existing.db').as_posix()}"
    monkeypatch.setenv("TRUSAMPLE_DATABASE_URL", url)
    config = Config(str(Path(__file__).parents[1] / "alembic.ini"))
    command.upgrade(config, "0001")
    engine = create_db_engine(url)
    with Session(engine) as session:
        project_id = _add_old_project(session)
        # Not session.add: that would also write columns added by later migrations.
        session.execute(
            insert(ProjectFile).values(
                project_id=project_id,
                original_filename="a.csv",
                source_type=SourceType.LOCAL_UPLOAD,
                lineage_key="local:a.csv",
                version=1,
                file_type="csv",
                size_bytes=1,
                sha256="0" * 64,
                storage_key="key",
                uploaded_by="alice",
            )
        )
        session.commit()

    command.upgrade(config, "head")
    with Session(engine) as session:
        file = session.scalars(select(ProjectFile)).one()
        assert (file.storage_key, file.processing_error_code) == ("key", None)
    engine.dispose()


@pytest.mark.parametrize(
    "content, file_id, file_version",
    [(None, None, None), ("text", "f", 1), (None, "f", None), ("text", None, 1)],
)
def test_migrated_database_enforces_text_or_file(
    tmp_path, monkeypatch, content, file_id, file_version
):
    url = f"sqlite:///{(tmp_path / 'rules.db').as_posix()}"
    monkeypatch.setenv("TRUSAMPLE_DATABASE_URL", url)
    command.upgrade(Config(str(Path(__file__).parents[1] / "alembic.ini")), "head")
    engine = create_db_engine(url)
    with engine.connect() as connection:
        connection.execute(text("PRAGMA foreign_keys=OFF"))
        insert = text(
            "INSERT INTO research_items (id, project_id, kind, title, content, file_id,"
            " file_version, created_by, created_at, updated_at) VALUES"
            " ('i', 'p', 'note', 't', :content, :file_id, :file_version, 'a', 'd', 'd')"
        )
        with pytest.raises(IntegrityError, match="CHECK"):
            connection.execute(
                insert,
                {"content": content, "file_id": file_id, "file_version": file_version},
            )
    engine.dispose()


def _contents(engine):
    """Every table's definition and rows, apart from Alembic's own."""
    with engine.connect() as connection:
        tables = connection.execute(
            text("SELECT name, sql FROM sqlite_master WHERE name != 'alembic_version'")
        ).all()
        return set(tables), {
            name: connection.execute(text(f'SELECT * FROM "{name}"')).all()
            for name in inspect(engine).get_table_names()
            if name != "alembic_version"
        }


def test_jobs_and_activity_can_be_added_and_rolled_back(tmp_path, monkeypatch):
    url = f"sqlite:///{(tmp_path / 'rollback.db').as_posix()}"
    monkeypatch.setenv("TRUSAMPLE_DATABASE_URL", url)
    config = Config(str(Path(__file__).parents[1] / "alembic.ini"))
    command.upgrade(config, "0009")
    engine = create_db_engine(url)

    with Session(engine) as session:
        _add_old_project(session)
        session.commit()
    tables, rows = _contents(engine)

    command.upgrade(config, "0010")
    new_tables, new_rows = _contents(engine)
    assert tables < new_tables  # only additions
    assert new_rows == rows | {"jobs": [], "activity_events": []}

    command.downgrade(config, "0009")
    assert _contents(engine) == (tables, rows)
    engine.dispose()


def test_project_details_can_be_added_and_rolled_back(tmp_path, monkeypatch):
    url = f"sqlite:///{(tmp_path / 'details.db').as_posix()}"
    monkeypatch.setenv("TRUSAMPLE_DATABASE_URL", url)
    config = Config(str(Path(__file__).parents[1] / "alembic.ini"))
    command.upgrade(config, "0010")
    engine = create_db_engine(url)

    def rows():
        with engine.connect() as connection:
            return [
                connection.execute(text(f"SELECT * FROM {table}")).mappings().all()
                for table in ("projects", "experiments", "project_members")
            ]

    # Written the way the older code does, which knows nothing of the new columns.
    old_project = "INSERT INTO projects (id, name, created_at) VALUES (:id, 'Old', :now)"
    now = "2026-01-02 03:04:05.000000"
    with engine.begin() as connection:
        connection.execute(text(old_project), {"id": "1" * 32, "now": now})
        connection.execute(
            text("INSERT INTO project_members VALUES (:id, 'alice')"), {"id": "1" * 32}
        )
        connection.execute(
            text(
                "INSERT INTO experiments (id, project_id, name, created_by, created_at)"
                " VALUES (:id, :id, 'Trial', 'alice', :now)"
            ),
            {"id": "1" * 32, "now": now},
        )
    before = rows()

    command.upgrade(config, "0011")
    with engine.begin() as connection:
        connection.execute(text(old_project), {"id": "2" * 32, "now": now})
    with Session(engine) as session:
        projects = session.scalars(select(Project)).all()
        assert len(projects) == 2
        for project in projects:
            details = (project.description, project.category.value, project.status.value)
            assert details == ("", "Other", "active")
            assert project.updated_at == project.created_at
        session.delete(session.get(Project, projects[1].id))
        session.commit()

    command.downgrade(config, "0010")
    assert rows() == before
    engine.dispose()


def test_documents_can_be_added_and_rolled_back(tmp_path, monkeypatch):
    url = f"sqlite:///{(tmp_path / 'documents.db').as_posix()}"
    monkeypatch.setenv("TRUSAMPLE_DATABASE_URL", url)
    config = Config(str(Path(__file__).parents[1] / "alembic.ini"))
    command.upgrade(config, "0011")
    engine = create_db_engine(url)
    with Session(engine) as session:
        _add_old_project(session)
        session.commit()
    tables, rows = _contents(engine)

    command.upgrade(config, "0012")
    new_tables, new_rows = _contents(engine)
    assert tables < new_tables  # only additions
    assert new_rows == rows | {"documents": [], "document_requirements": []}

    command.downgrade(config, "0011")
    assert _contents(engine) == (tables, rows)
    engine.dispose()
