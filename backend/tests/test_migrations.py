from pathlib import Path

from alembic import command
from alembic.autogenerate import compare_metadata
from alembic.config import Config
from alembic.migration import MigrationContext
from sqlalchemy import inspect, select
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
        session.add(
            ProjectFile(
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
        assert session.scalars(select(ProjectFile)).one().storage_key == "key"
    engine.dispose()
