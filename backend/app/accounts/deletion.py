"""Deleting an account with everything that belongs to nobody else.

Projects with other members stay as they are, and only the membership goes. What the
person did in them stays too, marked with an ID that then leads to nobody.
"""

import logging
import uuid
from collections.abc import Sequence
from dataclasses import dataclass

from sqlalchemy import delete, exists, select, update
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session, aliased

from app.accounts import limits
from app.accounts.errors import NotAvailableError, NotSignedInError
from app.accounts.passwords import is_password
from app.accounts.service import lock_account
from app.database.models import (
    Account,
    AccountDevice,
    AccountEmail,
    AccountSession,
    AiConsent,
    Project,
    ProjectMember,
)
from app.project_brain.deletion import ProjectDeletionService
from app.project_brain.errors import ConflictError, InvalidError
from app.project_brain.transactions import transaction

# Log IDs only: never addresses, names or passwords.
logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class ProjectCounts:
    """What deleting the account does: own projects are deleted, shared ones stay."""

    own: int
    shared: int


@dataclass(frozen=True)
class AccountDetails:
    name: str
    email: str
    projects: ProjectCounts


class AccountDeletionService:
    def __init__(self, session: Session, projects: ProjectDeletionService):
        self._session = session
        self._projects = projects

    def details(self, user_id: str) -> AccountDetails:
        account = self._session.get(Account, uuid.UUID(user_id))
        if account is None:
            raise _signed_out_error()
        own, shared = self._projects_of(user_id)
        counts = ProjectCounts(len(own), len(shared))
        return AccountDetails(account.name, account.email, counts)

    def delete(self, *, user_id: str, password: str, expected: ProjectCounts) -> None:
        """Delete everything or nothing, and queue the deletion of the files.

        ``expected`` is what the person was shown. If it is different now, nothing is
        deleted, because they agreed to something else.
        """
        try:
            self._delete(user_id, password, expected)
        except OperationalError as error:
            if error.connection_invalidated:  # it may have been deleted
                raise
            logger.warning("Account not deleted, the database is busy id=%s", user_id)
            raise NotAvailableError(
                "busy", "TruSample is busy, so nothing was deleted. Try again."
            ) from error
        logger.info(
            "Account deleted id=%s projects=%d kept=%d",
            user_id, expected.own, expected.shared,
        )  # fmt: skip

    def _delete(self, user_id: str, password: str, expected: ProjectCounts) -> None:
        account_id = uuid.UUID(user_id)
        limited = limits.deletion_limits(user_id)
        attempts = limits.record(self._session, limited, limits.SIGN_IN)
        stored = self._session.scalar(
            select(Account.password_hash).where(Account.id == account_id)
        )
        self._session.rollback()  # no transaction is open during the work
        if stored is None:
            raise _signed_out_error()
        with limits.uncounted_if_busy(self._session, attempts):
            is_right = is_password(password, stored)
        if not is_right:
            # Not NotSignedInError: the session is fine.
            raise InvalidError(
                "wrong_password", "The password is not correct. Nothing was deleted."
            )
        with transaction(
            self._session,
            "account_in_use",
            "Something changed just now, so nothing was deleted. Try again.",
        ):
            # First, because on SQLite it makes all other changes wait, so that what is
            # read below stays true. Elsewhere it locks the account only.
            if not lock_account(
                self._session, account_id, Account.password_hash == stored
            ):
                raise _signed_out_error()  # deleted, or the password was changed
            self._delete_records(user_id, expected)

    def _delete_records(self, user_id: str, expected: ProjectCounts) -> None:
        self._lock_projects(user_id)
        own, shared = self._projects_of(user_id)
        if ProjectCounts(len(own), len(shared)) != expected:
            raise ConflictError(
                "projects_changed",
                "Your projects have changed, so nothing was deleted. Read again what"
                " will be deleted, and confirm it once more.",
            )
        for project_id in own:
            self._projects.delete_records(project_id)
        account_id = uuid.UUID(user_id)
        email = select(Account.email).where(Account.id == account_id).scalar_subquery()
        for statement in (
            delete(ProjectMember).where(ProjectMember.user_id == user_id),
            delete(AiConsent).where(AiConsent.user_id == user_id),
            delete(AccountSession).where(AccountSession.account_id == account_id),
            delete(AccountDevice).where(AccountDevice.account_id == account_id),
            delete(AccountEmail).where(AccountEmail.email == email),
            delete(Account).where(Account.id == account_id),
        ):
            self._session.execute(
                statement.execution_options(synchronize_session=False)
            )
        [limit] = limits.deletion_limits(user_id)
        limits.forget(self._session, keys=[limit.key])

    def _lock_projects(self, user_id: str) -> None:
        """Of members who leave at the same time, the last must notice it is the last."""
        ids = self._session.scalars(
            select(ProjectMember.project_id).where(ProjectMember.user_id == user_id)
        ).all()
        for project_id in sorted(ids):  # always in one order, so that nobody deadlocks
            self._session.execute(
                update(Project)
                .where(Project.id == project_id)
                .values(name=Project.name)
                .execution_options(synchronize_session=False)
            )

    def _projects_of(
        self, user_id: str
    ) -> tuple[Sequence[uuid.UUID], Sequence[uuid.UUID]]:
        """Those that only this person can open, and those that others can open too."""
        other = aliased(ProjectMember)
        is_shared = exists().where(
            other.project_id == ProjectMember.project_id, other.user_id != user_id
        )
        projects = self._session.execute(
            select(ProjectMember.project_id, is_shared).where(
                ProjectMember.user_id == user_id
            )
        ).all()
        return [p for p, shared in projects if not shared], [
            p for p, shared in projects if shared
        ]


def _signed_out_error() -> NotSignedInError:
    return NotSignedInError("not_authenticated", "You are not signed in any more.")
