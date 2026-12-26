"""Transaction handling shared by the Project Brain services."""

from collections.abc import Iterator
from contextlib import contextmanager

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session
from sqlalchemy.orm.exc import StaleDataError

from app.project_brain.errors import ConflictError


@contextmanager
def transaction(session: Session, code: str, message: str) -> Iterator[None]:
    """Commit on success; undo everything on any error.

    If a simultaneous change makes the commit impossible, raise ConflictError
    with the given code and message.
    """
    try:
        yield
        session.commit()
    except (IntegrityError, StaleDataError) as error:
        session.rollback()
        raise ConflictError(code, message) from error
    except BaseException:
        session.rollback()
        raise
