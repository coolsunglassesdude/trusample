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


def test_upgrade_keeps_existing_files(tmp_path, monkeypatch):
    url = f"sqlite:///{(tmp_path / 'existing.db').as_posix()}"
    monkeypatch.setenv("TRUSAMPLE_DATABASE_URL", url)
    config = Config(str(Path(__file__).parents[1] / "alembic.ini"))
    command.upgrade(config, "0001")
    engine = create_db_engine(url)
    with Session(engine) as session:
        project = Project(name="Existing")
        session.add(project)
        session.flush()
        # Not session.add: that would also write columns added by later migrations.
        session.execute(
            insert(ProjectFile).values(
                project_id=project.id,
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


def test_jobs_and_activity_can_be_added_and_rolled_back(tmp_path, monkeypatch):
    url = f"sqlite:///{(tmp_path / 'rollback.db').as_posix()}"
    monkeypatch.setenv("TRUSAMPLE_DATABASE_URL", url)
    config = Config(str(Path(__file__).parents[1] / "alembic.ini"))
    command.upgrade(config, "0009")
    engine = create_db_engine(url)

    def contents():
        """Every table's definition and rows, apart from Alembic's own."""
        with engine.connect() as connection:
            tables = connection.execute(
                text("SELECT name, sql FROM sqlite_master WHERE name != 'alembic_version'")
            ).all()
            names = [name for name in inspect(engine).get_table_names()]
            return set(tables), {
                name: connection.execute(text(f'SELECT * FROM "{name}"')).all()
                for name in names
                if name != "alembic_version"
            }

    with Session(engine) as session:
        session.add(Project(name="Existing"))
        session.commit()
    tables, rows = contents()

    command.upgrade(config, "0010")
    new_tables, new_rows = contents()
    assert tables < new_tables  # only additions
    assert new_rows == rows | {"jobs": [], "activity_events": []}

    command.downgrade(config, "0009")
    assert contents() == (tables, rows)
    engine.dispose()
