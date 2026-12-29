"""Which database errors only mean that the database is busy.

Only PostgreSQL reports them, and trying again usually works.
"""

from sqlalchemy.exc import OperationalError

_DEADLOCK = "40P01"
_WAITED_TOO_LONG = "55P03"  # see ``lock_timeout`` in connection.py


def is_deadlock(error: OperationalError) -> bool:
    """Two transactions waited for each other, so this one was undone."""
    return _code(error) == _DEADLOCK


def is_busy(error: OperationalError) -> bool:
    """The transaction was undone, because others were working on the same records."""
    return _code(error) in (_DEADLOCK, _WAITED_TOO_LONG)


def _code(error: OperationalError) -> str | None:
    return getattr(error.orig, "sqlstate", None)
