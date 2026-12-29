"""Database engine and session setup."""

from collections.abc import Mapping
from pathlib import Path

from sqlalchemy import Engine, create_engine, event
from sqlalchemy.engine import make_url

from app.config import Settings

# How long a request may wait for a free connection, for the database to answer when
# connecting, and for records that another transaction is changing.
_POOL_SECONDS = 10
_CONNECT_SECONDS = 10
_LOCK_SECONDS = 15

_IN_PRODUCTION = ("postgresql",)


def open_database(settings: Settings) -> Engine:
    """The database of the settings. In production, only PostgreSQL is accepted.

    Hosts replace the files of a server, so records in SQLite would be lost unnoticed.
    """
    kind = make_url(settings.database_url).get_backend_name()
    if settings.environment == "production" and kind not in _IN_PRODUCTION:
        raise ValueError(
            "TRUSAMPLE_DATABASE_URL must be the address of a PostgreSQL database. SQLite"
            " is for local development, and needs TRUSAMPLE_ENVIRONMENT=development"
        )
    return create_db_engine(
        settings.database_url, connections=settings.database_connections
    )


def create_db_engine(database_url: str, *, connections: int = 15) -> Engine:
    url = make_url(database_url)
    if url.get_backend_name() != "sqlite":
        return create_engine(
            url,
            pool_pre_ping=True,
            pool_size=min(connections, 5),  # that stay open when nobody needs them
            max_overflow=max(connections - 5, 0),
            pool_timeout=_POOL_SECONDS,
            connect_args=_limits(url.query),
        )

    if url.database and url.database != ":memory:":
        Path(url.database).parent.mkdir(parents=True, exist_ok=True)
    engine = create_engine(url, connect_args={"check_same_thread": False})

    @event.listens_for(engine, "connect")
    def _enforce_foreign_keys(dbapi_connection, _record):
        dbapi_connection.execute("PRAGMA foreign_keys=ON")

    return engine


def _limits(chosen: Mapping[str, object]) -> dict[str, object]:
    """What a new connection to PostgreSQL gets. The address may choose differently."""
    limits = {
        "connect_timeout": _CONNECT_SECONDS,
        # Times are read in UTC, wherever the database is.
        "options": f"-c lock_timeout={_LOCK_SECONDS}s -c timezone=UTC",
    }
    return {name: value for name, value in limits.items() if name not in chosen}
