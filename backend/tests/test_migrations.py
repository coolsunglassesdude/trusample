import json
import uuid
from pathlib import Path

import pytest
from alembic import command
from alembic.autogenerate import compare_metadata
from alembic.config import Config
from alembic.migration import MigrationContext
from fastapi.testclient import TestClient
from sqlalchemy import insert, inspect, select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.config import Settings
from app.database.connection import create_db_engine
from app.database.models import Base, Project, ProjectFile, SourceType
from app.jobs.worker import JobWorker
from app.main import create_app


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


def test_datasets_become_versions_and_can_be_rolled_back(tmp_path, monkeypatch):
    url = f"sqlite:///{(tmp_path / 'datasets.db').as_posix()}"
    monkeypatch.setenv("TRUSAMPLE_DATABASE_URL", url)
    monkeypatch.setenv("TRUSAMPLE_STORAGE_DIR", str(tmp_path / "originals"))
    monkeypatch.setenv("TRUSAMPLE_ENVIRONMENT", "development")
    monkeypatch.setenv("TRUSAMPLE_AUTH_MODE", "dev_header")
    config = Config(str(Path(__file__).parents[1] / "alembic.ini"))
    command.upgrade(config, "0012")
    engine = create_db_engine(url)
    storage = tmp_path / "originals"
    storage.mkdir()

    def add(number, filename, replaces=None):
        """Add a dataset as it was stored before versions existed."""
        (storage / f"{number}.csv").write_bytes(b"plot,height_cm\nP1,3\n")
        common = {"id": str(number) * 32, "now": f"2026-01-0{number} 00:00:00.000000"}
        with engine.begin() as connection:
            connection.execute(
                text(
                    "INSERT INTO project_files (id, project_id, original_filename,"
                    " source_type, lineage_key, version, file_type, size_bytes, sha256,"
                    " storage_key, processing_status, uploaded_by, uploaded_at) VALUES"
                    " (:id, :project, :name, 'local_upload', :id, 1, 'csv', 20, 'x',"
                    " :key, 'completed', 'alice', :now)"
                ),
                common
                | {"project": project, "name": filename, "key": f"{number}.csv"},
            )
            connection.execute(
                text(
                    "INSERT INTO datasets (id, project_id, experiment_id, file_id,"
                    " file_version, header_row, replaces_dataset_id, inspection,"
                    " created_by, created_at) VALUES (:id, :project, :project, :id, 1, 1,"
                    " :replaces, '{}', 'alice', :now)"
                ),
                common | {"project": project, "replaces": replaces and str(replaces) * 32},
            )

    with Session(engine) as session:
        project = _add_old_project(session).hex
        session.commit()
    with engine.begin() as connection:
        connection.execute(
            text(
                "INSERT INTO experiments (id, project_id, name, created_by, created_at)"
                " VALUES (:id, :id, 'Trial', 'alice', '2026-01-01 00:00:00.000000')"
            ),
            {"id": project},
        )
        connection.execute(
            text("INSERT INTO project_members VALUES (:id, 'alice')"), {"id": project}
        )
    add(1, "yield.csv")
    add(2, "yield v2.csv", replaces=1)
    add(3, "Yield.csv")
    add(4, "yield v3.csv", replaces=2)
    tables, rows = _contents(engine)

    command.upgrade(config, "0013")
    new_tables, new_rows = _contents(engine)
    assert tables < new_tables  # only additions
    added = {"named_datasets", "dataset_versions", "jobs"}
    assert {k: v for k, v in new_rows.items() if k not in added} == {
        k: v for k, v in rows.items() if k not in added
    }
    assert len(new_rows["jobs"]) == 4

    command.upgrade(config, "head")  # as the application expects
    app = create_app(Settings(_env_file=None))
    worker = JobWorker(app.state.session_factory, app.state.jobs)
    while worker.run_next():
        pass
    client = TestClient(app, headers={"X-User-Id": "alice"})
    base = f"/api/v1/projects/{uuid.UUID(project)}/datasets"
    first, third = str(uuid.UUID("1" * 32)), str(uuid.UUID("3" * 32))
    assert [
        (v["datasetId"], v["name"], v["version"], v["status"], v["isLatest"])
        for v in client.get(base).json()
    ] == [
        (first, "yield", 3, "processed", True),
        (third, "Yield (2)", 1, "processed", True),
        (first, "yield", 2, "processed", False),
        (first, "yield", 1, "processed", False),
    ]
    overview = client.get(f"{base}/{first}/versions/1").json()
    assert overview["inspection"]["preview"] == [["P1", "3"]]
    app.state.engine.dispose()

    command.downgrade(config, "0012")
    assert _contents(engine) == (tables, rows)
    engine.dispose()


def test_mappings_and_research_sets_can_be_added_and_rolled_back(tmp_path, monkeypatch):
    url = f"sqlite:///{(tmp_path / 'mappings.db').as_posix()}"
    monkeypatch.setenv("TRUSAMPLE_DATABASE_URL", url)
    config = Config(str(Path(__file__).parents[1] / "alembic.ini"))
    command.upgrade(config, "0013")
    engine = create_db_engine(url)
    with Session(engine) as session:
        project = _add_old_project(session).hex
        session.commit()
    now = "2026-01-01 00:00:00.000000"
    row = {"id": project, "now": now}
    with engine.begin() as connection:
        for statement in (
            "INSERT INTO experiments (id, project_id, name, created_by, created_at)"
            " VALUES (:id, :id, 'Trial', 'alice', :now)",
            "INSERT INTO project_files (id, project_id, original_filename, source_type,"
            " lineage_key, version, file_type, size_bytes, sha256, storage_key,"
            " processing_status, uploaded_by, uploaded_at) VALUES (:id, :id, 'a.csv',"
            " 'local_upload', 'a', 1, 'csv', 1, 'x', 'a.csv', 'completed', 'alice', :now)",
            "INSERT INTO datasets (id, project_id, experiment_id, file_id, file_version,"
            " header_row, inspection, created_by, created_at)"
            " VALUES (:id, :id, :id, :id, 1, 1, '{}', 'alice', :now)",
            "INSERT INTO column_mappings (dataset_id, column_position, role,"
            " methodology_version, confirmed_by, confirmed_at)"
            " VALUES (:id, 1, 'sample_id', 1, 'alice', :now)",
            "INSERT INTO named_datasets (id, project_id, experiment_id, name, name_key,"
            " description, created_by, created_at)"
            " VALUES (:id, :id, :id, 'A', 'a', '', 'alice', :now)",
            "INSERT INTO dataset_versions (id, dataset_id, version, file_id, status,"
            " table_id) VALUES (:id, :id, 1, :id, 'processed', :id)",
            "INSERT INTO documents (id, project_id, file_id, category, status)"
            " VALUES (:id, :id, :id, 'methodology', 'processed')",
        ):
            connection.execute(text(statement), row)
    tables, rows = _contents(engine)

    command.upgrade(config, "0014")
    new_tables, new_rows = _contents(engine)
    assert tables < new_tables  # only additions
    added = {
        "dataset_mappings", "preparation_entries", "research_sets", "research_passages",
    }  # fmt: skip
    assert new_rows == rows | {name: [] for name in added}

    with engine.begin() as connection:  # rolling back also works once they are used
        for statement in (
            "INSERT INTO dataset_mappings VALUES (:id, :id, 1, 'Yield', 'alice', :now)",
            "INSERT INTO preparation_entries VALUES (:id, :id, 1, 'Did', 'alice', :now)",
            "INSERT INTO research_sets VALUES (:id, 'alice', :now)",
            "INSERT INTO research_passages VALUES (:id, :id, 1, :id, 's', 't', '[]', 1)",
        ):
            connection.execute(text(statement), row)
    command.downgrade(config, "0013")
    assert _contents(engine) == (tables, rows)
    engine.dispose()


def test_runs_can_be_added_and_rolled_back(tmp_path, monkeypatch):
    url = f"sqlite:///{(tmp_path / 'runs.db').as_posix()}"
    monkeypatch.setenv("TRUSAMPLE_DATABASE_URL", url)
    config = Config(str(Path(__file__).parents[1] / "alembic.ini"))
    command.upgrade(config, "0014")
    engine = create_db_engine(url)
    with Session(engine) as session:
        project = _add_old_project(session).hex
        session.commit()
    row = {"id": project, "now": "2026-01-01 00:00:00.000000"}
    with engine.begin() as connection:
        for statement in (
            "INSERT INTO experiments (id, project_id, name, created_by, created_at)"
            " VALUES (:id, :id, 'Trial', 'alice', :now)",
            "INSERT INTO project_files (id, project_id, original_filename, source_type,"
            " lineage_key, version, file_type, size_bytes, sha256, storage_key,"
            " processing_status, uploaded_by, uploaded_at) VALUES (:id, :id, 'a.csv',"
            " 'local_upload', 'a', 1, 'csv', 1, 'x', 'a.csv', 'completed', 'alice', :now)",
            "INSERT INTO named_datasets (id, project_id, experiment_id, name, name_key,"
            " description, created_by, created_at)"
            " VALUES (:id, :id, :id, 'A', 'a', '', 'alice', :now)",
            "INSERT INTO dataset_versions (id, dataset_id, version, file_id, status)"
            " VALUES (:id, :id, 1, :id, 'processed')",
        ):
            connection.execute(text(statement), row)
    tables, rows = _contents(engine)

    command.upgrade(config, "0015")
    new_tables, new_rows = _contents(engine)
    assert tables < new_tables  # only additions
    added = {"dataset_runs", "run_findings", "finding_reviews"}
    assert new_rows == rows | {name: [] for name in added}

    with engine.begin() as connection:  # rolling back also works once they are used
        for statement in (
            "INSERT INTO dataset_runs (id, number, project_id, version_id, type, status,"
            " checks, mappings, rule_set_version, error_count, warning_count,"
            " information_count, needs_review_count, started_by, started_at)"
            " VALUES (:id, 1, :id, :id, 'general', 'queued', '[]', '[]', 1, 0, 0, 0, 0,"
            " 'alice', :now)",
            "INSERT INTO run_findings (id, run_id, position, check_name, severity, title,"
            " description, rule, rows, evidence)"
            " VALUES (:id, :id, 1, 'missing_data', 'error', 't', 'd', 'r', '[2]', '[]')",
            "INSERT INTO finding_reviews VALUES (:id, 'reviewed', 'alice', :now)",
            "INSERT INTO jobs (id, kind, payload, status, attempts, created_at)"
            " VALUES (:id, 'validate_dataset', '{}', 'queued', 0, :now)",
        ):
            connection.execute(text(statement), row)
    command.downgrade(config, "0014")
    assert _contents(engine) == (tables, rows)
    engine.dispose()


def test_finding_explanations_can_be_added_and_rolled_back(tmp_path, monkeypatch):
    url = f"sqlite:///{(tmp_path / 'explanations.db').as_posix()}"
    monkeypatch.setenv("TRUSAMPLE_DATABASE_URL", url)
    config = Config(str(Path(__file__).parents[1] / "alembic.ini"))
    command.upgrade(config, "0015")
    engine = create_db_engine(url)
    with Session(engine) as session:
        _add_old_project(session)
        session.commit()
    tables, rows = _contents(engine)

    command.upgrade(config, "0016")
    new_tables, new_rows = _contents(engine)
    assert tables < new_tables  # only additions
    added = {"explanation_requests", "finding_explanations"}
    assert new_rows == rows | {name: [] for name in added}

    with engine.begin() as connection:
        connection.execute(
            text(
                "INSERT INTO jobs (id, kind, payload, status, attempts, created_at)"
                " VALUES ('1', 'explain_findings', '{}', 'queued', 0, '2026-01-01')"
            )
        )
    command.downgrade(config, "0015")
    assert _contents(engine) == (tables, rows)
    engine.dispose()


def test_reports_can_be_added_and_rolled_back(tmp_path, monkeypatch):
    url = f"sqlite:///{(tmp_path / 'reports.db').as_posix()}"
    monkeypatch.setenv("TRUSAMPLE_DATABASE_URL", url)
    config = Config(str(Path(__file__).parents[1] / "alembic.ini"))
    command.upgrade(config, "0016")
    engine = create_db_engine(url)
    with Session(engine) as session:
        _add_old_project(session)
        session.commit()
    tables, rows = _contents(engine)

    command.upgrade(config, "0017")
    new_tables, new_rows = _contents(engine)
    assert tables < new_tables  # only additions
    assert new_rows == rows | {"reports": []}

    with engine.begin() as connection:
        connection.execute(
            text(
                "INSERT INTO jobs (id, kind, payload, status, attempts, created_at)"
                " VALUES ('1', 'write_report', '{}', 'queued', 0, '2026-01-01')"
            )
        )
    command.downgrade(config, "0016")
    assert _contents(engine) == (tables, rows)
    engine.dispose()


def test_accounts_can_be_added_and_rolled_back(tmp_path, monkeypatch):
    url = f"sqlite:///{(tmp_path / 'accounts.db').as_posix()}"
    monkeypatch.setenv("TRUSAMPLE_DATABASE_URL", url)
    config = Config(str(Path(__file__).parents[1] / "alembic.ini"))
    command.upgrade(config, "0017")
    engine = create_db_engine(url)
    with Session(engine) as session:
        _add_old_project(session)
        session.commit()
    tables, rows = _contents(engine)

    command.upgrade(config, "0018")
    new_tables, new_rows = _contents(engine)
    assert tables < new_tables  # only additions
    added = {"accounts", "account_emails", "account_sessions", "account_attempts"}
    assert new_rows == rows | {name: [] for name in added}

    with engine.begin() as connection:
        connection.execute(
            text(
                "INSERT INTO jobs (id, kind, payload, status, attempts, created_at)"
                " VALUES ('1', 'send_account_email', '{}', 'queued', 0, '2026-01-01')"
            )
        )
    command.downgrade(config, "0017")
    assert _contents(engine) == (tables, rows)
    engine.dispose()


def test_retired_numbers_can_be_added_and_rolled_back(tmp_path, monkeypatch):
    url = f"sqlite:///{(tmp_path / 'numbers.db').as_posix()}"
    monkeypatch.setenv("TRUSAMPLE_DATABASE_URL", url)
    config = Config(str(Path(__file__).parents[1] / "alembic.ini"))
    command.upgrade(config, "0019")
    engine = create_db_engine(url)
    with Session(engine) as session:
        _add_old_project(session)
        session.commit()
    tables, rows = _contents(engine)

    command.upgrade(config, "0020")
    new_tables, new_rows = _contents(engine)
    assert tables < new_tables  # only additions
    assert new_rows == rows | {"retired_numbers": []}
    command.downgrade(config, "0019")
    assert _contents(engine) == (tables, rows)
    engine.dispose()


def test_job_users_can_be_added_and_rolled_back(tmp_path, monkeypatch):
    url = f"sqlite:///{(tmp_path / 'users.db').as_posix()}"
    monkeypatch.setenv("TRUSAMPLE_DATABASE_URL", url)
    config = Config(str(Path(__file__).parents[1] / "alembic.ini"))
    command.upgrade(config, "0020")
    engine = create_db_engine(url)
    with engine.begin() as connection:
        connection.execute(
            text(
                "INSERT INTO jobs (id, kind, payload, status, attempts, created_at)"
                " VALUES ('1', 'process_document', '{}', 'queued', 0, '2026-01-01')"
            )
        )
    _, rows = _contents(engine)

    command.upgrade(config, "0021")
    _, new_rows = _contents(engine)
    # A job that was waiting still is, for nobody in particular.
    assert new_rows == rows | {"jobs": [(*rows["jobs"][0], None)]}
    command.downgrade(config, "0020")
    assert _contents(engine)[1] == rows
    engine.dispose()


def test_usage_can_be_added_and_rolled_back(tmp_path, monkeypatch):
    url = f"sqlite:///{(tmp_path / 'usage.db').as_posix()}"
    monkeypatch.setenv("TRUSAMPLE_DATABASE_URL", url)
    config = Config(str(Path(__file__).parents[1] / "alembic.ini"))
    command.upgrade(config, "0021")
    engine = create_db_engine(url)
    with Session(engine) as session:
        _add_old_project(session)
        session.commit()
    tables, rows = _contents(engine)

    command.upgrade(config, "0022")
    new_tables, new_rows = _contents(engine)
    assert tables < new_tables  # only additions
    assert new_rows == rows | {"usage_events": [], "usage_lock": [(1,)]}
    command.downgrade(config, "0021")
    assert _contents(engine) == (tables, rows)
    engine.dispose()


def test_the_finding_index_can_be_added_and_rolled_back(tmp_path, monkeypatch):
    """In both directions also after stopping between the change and its record."""
    url = f"sqlite:///{(tmp_path / 'index.db').as_posix()}"
    monkeypatch.setenv("TRUSAMPLE_DATABASE_URL", url)
    config = Config(str(Path(__file__).parents[1] / "alembic.ini"))
    command.upgrade(config, "0022")
    engine = create_db_engine(url)
    with Session(engine) as session:
        _add_old_project(session)
        session.commit()
    _, before = _contents(engine)

    def indexes():
        return {index["name"] for index in inspect(engine).get_indexes("run_findings")}

    def forget_the_last_step(version):
        with engine.begin() as connection:
            connection.execute(
                text("UPDATE alembic_version SET version_num = :v"), {"v": version}
            )

    others = indexes()
    for _ in range(2):
        command.upgrade(config, "0023")
        assert indexes() - others == {"ix_run_findings_requirement_id"}
        assert _contents(engine)[1] == before
        forget_the_last_step("0022")
    forget_the_last_step("0023")
    for _ in range(2):
        command.downgrade(config, "0022")
        assert indexes() == others
        assert _contents(engine)[1] == before
        forget_the_last_step("0023")
    engine.dispose()


def test_consent_and_terms_can_be_added_and_rolled_back(tmp_path, monkeypatch):
    url = f"sqlite:///{(tmp_path / 'consent.db').as_posix()}"
    monkeypatch.setenv("TRUSAMPLE_DATABASE_URL", url)
    config = Config(str(Path(__file__).parents[1] / "alembic.ini"))
    command.upgrade(config, "0023")
    engine = create_db_engine(url)
    with engine.begin() as connection:
        for statement in (
            "INSERT INTO accounts (id, email, name, password_hash, created_at)"
            " VALUES ('1', 'a@example.org', 'A', 'x', '2026-01-01')",
            "INSERT INTO account_emails (id, kind, email, created_at)"
            " VALUES ('2', 'reset', 'a@example.org', '2026-01-01')",
        ):
            connection.execute(text(statement))
    with Session(engine) as session:
        _add_old_project(session)
        session.commit()
    tables, rows = _contents(engine)

    command.upgrade(config, "0024")
    _, new_rows = _contents(engine)
    # Nobody has agreed to anything yet.
    assert new_rows == rows | {
        "ai_consents": [],
        "accounts": [(*rows["accounts"][0], None, None)],
        "account_emails": [(*rows["account_emails"][0], None, None)],
    }
    add = "INSERT INTO ai_consents (id, user_id, version, given_at) VALUES (:id, :u, 1, 'x')"
    with engine.begin() as connection:
        connection.execute(text(add), {"id": "1", "u": "a"})
        connection.execute(text(add), {"id": "2", "u": "b"})
    with pytest.raises(IntegrityError), engine.begin() as connection:
        connection.execute(text(add), {"id": "3", "u": "a"})
    command.downgrade(config, "0023")
    assert _contents(engine) == (tables, rows)
    engine.dispose()


def test_known_browsers_can_be_added_and_rolled_back(tmp_path, monkeypatch):
    url = f"sqlite:///{(tmp_path / 'devices.db').as_posix()}"
    monkeypatch.setenv("TRUSAMPLE_DATABASE_URL", url)
    config = Config(str(Path(__file__).parents[1] / "alembic.ini"))
    command.upgrade(config, "0018")
    engine = create_db_engine(url)
    with engine.begin() as connection:
        connection.execute(
            text(
                "INSERT INTO accounts (id, email, name, password_hash, created_at)"
                " VALUES ('1', 'a@example.org', 'A', 'x', '2026-01-01')"
            )
        )
    tables, rows = _contents(engine)

    command.upgrade(config, "0019")
    new_tables, new_rows = _contents(engine)
    assert new_tables - tables
    assert new_rows == rows | {"account_devices": []}
    command.downgrade(config, "0018")
    assert _contents(engine) == (tables, rows)
    engine.dispose()


def test_prepared_rows_can_be_added_and_rolled_back(tmp_path, monkeypatch):
    url = f"sqlite:///{(tmp_path / 'rows.db').as_posix()}"
    monkeypatch.setenv("TRUSAMPLE_DATABASE_URL", url)
    config = Config(str(Path(__file__).parents[1] / "alembic.ini"))
    command.upgrade(config, "0024")
    engine = create_db_engine(url)
    with Session(engine) as session:
        project = _add_old_project(session).hex
        session.commit()
    now = "2026-01-01 00:00:00.000000"
    with engine.begin() as connection:

        def add(statement, **values):
            connection.execute(text(statement), {"p": project, "now": now} | values)

        add(
            "INSERT INTO experiments (id, project_id, name, created_by, created_at)"
            " VALUES (:p, :p, 'Trial', 'alice', :now)"
        )
        add(
            "INSERT INTO named_datasets (id, project_id, experiment_id, name, name_key,"
            " description, created_by, created_at)"
            " VALUES (:p, :p, :p, 'Yield', 'yield', '', 'alice', :now)"
        )
        for number, status in enumerate(("processed", "failed", "processing"), 1):
            values = {"id": str(number) * 32, "n": number, "status": status}
            add(
                "INSERT INTO project_files (id, project_id, original_filename,"
                " source_type, lineage_key, version, file_type, size_bytes, sha256,"
                " storage_key, processing_status, uploaded_by, uploaded_at) VALUES"
                " (:id, :p, 'a.csv', 'local_upload', 'a', :n, 'csv', 20, 'x', :id,"
                " 'completed', 'bob', :now)",
                **values,
            )
            if status == "processed":
                add(
                    "INSERT INTO datasets (id, project_id, experiment_id, file_id,"
                    " file_version, header_row, inspection, created_by, created_at)"
                    " VALUES (:id, :p, :p, :id, 1, 1, '{}', 'bob', :now)",
                    **values,
                )
            add(
                "INSERT INTO dataset_versions (id, dataset_id, version, file_id, status,"
                " table_id) VALUES (:id, :p, :n, :id, :status, :table)",
                table=values["id"] if status == "processed" else None,
                **values,
            )
    tables, rows = _contents(engine)

    command.upgrade(config, "0025")
    _, new_rows = _contents(engine)
    jobs = new_rows.pop("jobs")
    assert rows.pop("jobs") == []
    assert new_rows == rows | {"datasets": [(*rows["datasets"][0], None, None)]}
    assert len(jobs) == 1  # only what was read needs a copy
    with engine.connect() as connection:
        kind, payload, user, status = connection.execute(
            text("SELECT kind, payload, user_id, status FROM jobs")
        ).one()
        assert (kind, user, status) == ("process_dataset_version", "bob", "queued")
        assert json.loads(payload) == {
            "version_id": str(uuid.UUID("1" * 32)),
            "project_id": str(uuid.UUID(project)),
        }
    command.downgrade(config, "0024")
    old_tables, old_rows = _contents(engine)
    assert old_tables == tables
    assert old_rows == rows | {"jobs": jobs}  # the code from before ignores that job
    engine.dispose()
