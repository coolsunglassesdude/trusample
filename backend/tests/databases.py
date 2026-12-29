"""Where the tests keep their records.

SQLite files, unless TRUSAMPLE_TEST_DATABASE_URL is the address of a PostgreSQL server. Its
user must be allowed to create databases. The tests only use databases that they create
there themselves, and delete them at the end.
"""

import os
import uuid
from pathlib import Path

from sqlalchemy import URL, Engine, create_engine, delete, inspect, select, text
from sqlalchemy.engine import make_url

from app.database.connection import create_db_engine
from app.database.models import Base, UsageLock

_SERVER = os.environ.get("TRUSAMPLE_TEST_DATABASE_URL")
IS_POSTGRESQL = bool(_SERVER)

_created: list[str] = []
_free: list[str] = []


def new_url(folder: Path) -> str:
    """The address of an empty database without tables."""
    name = f"trusample_test_{uuid.uuid4().hex}"
    if not IS_POSTGRESQL:
        return f"sqlite:///{(folder / f'{name}.db').as_posix()}"
    _on_server(f"CREATE DATABASE {name} TEMPLATE template0")
    _created.append(name)
    return make_url(_SERVER).set(database=name).render_as_string(hide_password=False)


def borrow(folder: Path) -> str:
    """The address of a database without records. Creating one takes PostgreSQL long."""
    if _free:
        return _free.pop()
    url = new_url(folder)
    if IS_POSTGRESQL:
        engine = create_db_engine(url)
        Base.metadata.create_all(engine)
        _empty(engine)
    return url


def give_back(url: str) -> None:
    if IS_POSTGRESQL:
        _empty(create_db_engine(url))
        _free.append(url)


def drop_all() -> None:
    for name in _created:
        _on_server(f"DROP DATABASE IF EXISTS {name} WITH (FORCE)")


def impatient(url: str | URL) -> URL:
    """The same database, for someone who hardly waits for others."""
    wait = {"options": "-c lock_timeout=200"} if IS_POSTGRESQL else {"timeout": "0.1"}
    return make_url(url).update_query_dict(wait)


def definitions(engine: Engine) -> set:
    """How everything in the database is defined, apart from Alembic's own table."""
    query = _POSTGRESQL_DEFINITIONS if IS_POSTGRESQL else _SQLITE_DEFINITIONS
    with engine.connect() as connection:
        return set(connection.execute(text(query)).all())


def stored_bytes(engine: Engine) -> bytes:
    """Everything that can be found in the database."""
    if not IS_POSTGRESQL:
        engine.dispose()
        return Path(engine.url.database).read_bytes()
    with engine.connect() as connection:
        rows = [
            str(row)
            for name in inspect(engine).get_table_names()
            for row in connection.execute(text(f'SELECT t::text FROM "{name}" t'))
        ]
    return "\n".join(rows).encode()


def _on_server(statement: str) -> None:
    engine = create_engine(_SERVER, isolation_level="AUTOCOMMIT")
    with engine.connect() as connection:
        connection.execute(text(statement))
    engine.dispose()


def _empty(engine: Engine) -> None:
    others = "SELECT pid FROM pg_stat_activity WHERE datname = current_database()"
    with engine.begin() as connection:
        connection.execute(
            text(
                f"SELECT pg_terminate_backend(pid) FROM ({others}) AS others"
                " WHERE pid <> pg_backend_pid()"
            )
        )
        for table in reversed(Base.metadata.sorted_tables):
            if table is not UsageLock.__table__:
                connection.execute(delete(table))
        # The migrations add its only row.
        if connection.scalar(select(UsageLock.id)) is None:
            connection.execute(UsageLock.__table__.insert().values(id=1))
    engine.dispose()


_SQLITE_DEFINITIONS = (
    "SELECT name, sql FROM sqlite_master WHERE name != 'alembic_version'"
)
_POSTGRESQL_DEFINITIONS = """
    SELECT table_name, concat_ws(' ', column_name, data_type, character_maximum_length,
        is_nullable, column_default)
    FROM information_schema.columns
    WHERE table_schema = 'public' AND table_name <> 'alembic_version'
    UNION ALL
    SELECT tablename, indexdef FROM pg_indexes
    WHERE schemaname = 'public' AND tablename <> 'alembic_version'
    UNION ALL
    SELECT conrelid::regclass::text, conname || ' ' || pg_get_constraintdef(oid)
    FROM pg_constraint
    WHERE connamespace = 'public'::regnamespace
        AND conrelid::regclass::text <> 'alembic_version'
"""
