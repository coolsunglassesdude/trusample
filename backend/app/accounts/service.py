"""Accounts, sessions and emailed links.

An account exists only once its address is confirmed. Until then, what was typed is kept
with the emailed link, so a link always confirms the name and password it was sent for.

Passwords, links and sessions are stored as hashes only. Whether an address has an account
is told to nobody but the owner of the address.
"""

import hashlib
import logging
import secrets
import uuid
from datetime import timedelta

from sqlalchemy import and_, delete, or_, select, update
from sqlalchemy.orm import Session

from app.accounts import limits
from app.accounts.errors import NotAllowedError, NotAvailableError, NotSignedInError
from app.accounts.passwords import NO_PASSWORD, hash_password, is_password
from app.config import Settings
from app.database.models import (
    Account,
    AccountAttempt,
    AccountEmail,
    AccountEmailKind,
    AccountSession,
    utc_now,
)
from app.jobs.queue import JobQueue
from app.project_brain.errors import ConflictError, InvalidError
from app.project_brain.transactions import transaction

# Log IDs only: never addresses, names, passwords, links or session tokens.
logger = logging.getLogger(__name__)

SEND_EMAIL = "send_account_email"
# How long a sign-up can still be confirmed with a new link.
_PENDING = timedelta(days=7)


def hash_token(token: str) -> str:
    """Enough for a long random token, unlike for a password."""
    return hashlib.sha256(token.encode()).hexdigest()


class AccountService:
    def __init__(self, session: Session, settings: Settings, jobs: JobQueue):
        self._session = session
        self._settings = settings
        self._jobs = jobs

    # Signing up

    def sign_up(self, *, name: str, email: str, password: str, address: str) -> None:
        self._count_email(email, address)
        password_hash = hash_password(password)
        with self._saving():
            if find_account(self._session, email):
                self._add_email(AccountEmailKind.ALREADY_REGISTERED, email)
            else:
                self._add_email(
                    AccountEmailKind.CONFIRM,
                    email,
                    name=name,
                    password_hash=password_hash,
                )

    def resend_confirmation(self, *, email: str, address: str) -> None:
        self._count_email(email, address)
        with self._saving():
            self._add_email(AccountEmailKind.CONFIRM, email)

    def confirm(self, token: str) -> None:
        """Create the account that the link was sent for."""
        link = self._link(AccountEmailKind.CONFIRM, token)
        account = Account(
            id=uuid.uuid4(),
            email=link.email,
            name=link.name,
            password_hash=link.password_hash,
        )
        code, message = (
            "already_confirmed",
            "This address is already confirmed. Sign in.",
        )
        with transaction(self._session, code, message):
            if find_account(self._session, link.email):
                raise ConflictError(code, message)
            self._session.add(account)
            self._delete_emails(AccountEmailKind.CONFIRM, link.email)
        logger.info("Account created id=%s", account.id)

    # Sessions

    def sign_in(self, *, email: str, password: str, address: str) -> str:
        """Return the token of a new session."""
        limited = limits.sign_in_limits(email, address)
        attempts = limits.record(self._session, limited, limits.SIGN_IN)
        account = find_account(self._session, email)
        pending = None if account else find_sign_up(self._session, email)
        stored = (
            (account or pending).password_hash if account or pending else NO_PASSWORD
        )
        self._session.rollback()  # no transaction is open during the work
        if not is_password(password, stored):
            raise NotSignedInError(
                "wrong_credentials", "The email address or password is not correct."
            )
        if account is None:
            # Said only to someone who knows the password of the sign-up.
            raise NotAllowedError(
                "not_confirmed",
                "Confirm your email address first, with the link in the email we sent.",
            )

        token = secrets.token_urlsafe(32)
        now = utc_now()
        with self._saving():
            # Fails if the password was changed since it was checked.
            is_current = self._session.execute(
                update(Account)
                .where(Account.id == account.id, Account.password_hash == stored)
                .values(last_sign_in_at=now)
                .execution_options(synchronize_session=False)
            ).rowcount
            if not is_current:
                raise NotSignedInError(
                    "wrong_credentials", "The email address or password is not correct."
                )
            self._session.execute(
                delete(AccountSession)
                .where(AccountSession.expires_at <= now)
                .execution_options(synchronize_session=False)
            )
            self._session.add(
                AccountSession(
                    token_hash=hash_token(token),
                    account_id=account.id,
                    created_at=now,
                    expires_at=now + timedelta(days=self._settings.session_days),
                )
            )
            # Only failures count.
            self._session.execute(
                delete(AccountAttempt).where(
                    or_(
                        AccountAttempt.id.in_(attempts),
                        AccountAttempt.key == limited[0].key,
                    )
                )
            )
        logger.info("Signed in account=%s", account.id)
        return token

    def sign_out(self, token: str) -> None:
        with self._saving():
            self._session.execute(
                delete(AccountSession).where(
                    AccountSession.token_hash == hash_token(token)
                )
            )

    # Forgotten passwords

    def request_password_reset(self, *, email: str, address: str) -> None:
        self._count_email(email, address)
        with self._saving():
            self._add_email(AccountEmailKind.RESET, email)

    def reset_password(self, *, token: str, password: str, address: str) -> None:
        """Choose a new password. This signs out everywhere."""
        email = self._link(AccountEmailKind.RESET, token).email
        self._session.rollback()  # no transaction is open during the work
        password_hash = hash_password(password)
        limited = [limit.key for limit in limits.sign_in_limits(email, address)[:2]]
        with self._saving():
            # Of simultaneous uses, only one deletes the link.
            if not self._delete_emails(
                AccountEmailKind.RESET,
                email,
                AccountEmail.token_hash == hash_token(token),
            ):
                raise _link_error()
            account = find_account(self._session, email)
            account.password_hash = password_hash
            self._session.flush()
            self._delete_emails(AccountEmailKind.RESET, email)
            self._session.execute(
                delete(AccountSession).where(AccountSession.account_id == account.id)
            )
            self._session.execute(
                delete(AccountAttempt).where(AccountAttempt.key.in_(limited))
            )
        logger.info("Password changed account=%s", account.id)

    # Helpers

    def _count_email(self, email: str, address: str) -> None:
        if self._settings.email_mode == "disabled":
            raise NotAvailableError(
                "email_not_configured",
                "Email is not set up, so accounts can't be confirmed or reset yet.",
            )
        limits.record(self._session, limits.email_limits(email, address), limits.EMAILS)

    def _add_email(self, kind: AccountEmailKind, email: str, **values) -> None:
        """Queue an email. Its link is only made when it is sent.

        Whether there is anything to send is decided then too. Otherwise the time that a
        request takes would tell whether the address has an account.
        """
        self._session.execute(
            delete(AccountEmail)
            .where(AccountEmail.created_at < utc_now() - _PENDING)
            # SQLite's times have no zone, so Python can't compare loaded records.
            .execution_options(synchronize_session=False)
        )
        record = AccountEmail(id=uuid.uuid4(), kind=kind, email=email, **values)
        self._session.add(record)
        self._jobs.add(self._session, SEND_EMAIL, {"email_id": str(record.id)})

    def _link(self, kind: AccountEmailKind, token: str) -> AccountEmail:
        link = self._session.scalar(
            select(AccountEmail).where(
                AccountEmail.token_hash == hash_token(token),
                AccountEmail.kind == kind,
                AccountEmail.expires_at > utc_now(),
            )
        )
        if link is None:
            raise _link_error()
        return link

    def _delete_emails(self, kind: AccountEmailKind, email: str, *where) -> int:
        return self._session.execute(
            delete(AccountEmail)
            .where(and_(AccountEmail.kind == kind, AccountEmail.email == email, *where))
            .execution_options(synchronize_session=False)
        ).rowcount

    def _saving(self):
        return transaction(
            self._session, "edit_conflict", "Something changed meanwhile. Try again."
        )


def find_account(session: Session, email: str) -> Account | None:
    return session.scalar(select(Account).where(Account.email == email))


def find_sign_up(session: Session, email: str) -> AccountEmail | None:
    """The latest sign-up with this address that is not confirmed yet."""
    return session.scalar(
        select(AccountEmail)
        .where(
            AccountEmail.email == email,
            AccountEmail.kind == AccountEmailKind.CONFIRM,
            AccountEmail.password_hash.is_not(None),
            AccountEmail.created_at >= utc_now() - _PENDING,
        )
        .order_by(AccountEmail.created_at.desc())
        .limit(1)
    )


def _link_error() -> InvalidError:
    return InvalidError(
        "link_not_valid", "This link has been used already or is too old."
    )


def account_of(session: Session, token: str) -> uuid.UUID | None:
    """Who is signed in with this token, if anyone."""
    return session.scalar(
        select(AccountSession.account_id).where(
            AccountSession.token_hash == hash_token(token),
            AccountSession.expires_at > utc_now(),
        )
    )
