"""Accounts, sessions and emailed links.

An account exists only once its address is confirmed. Until then, what was typed is kept
with the emailed link. Anyone can sign up with any address, so confirming takes both the
link and the password that was typed: only whoever signed up knows the one, and only the
owner of the address gets the other.

Passwords, links and sessions are stored as hashes only. Whether an address has an account
is told to nobody but the owner of the address.
"""

import hashlib
import logging
import secrets
import uuid
from dataclasses import dataclass
from datetime import timedelta

from sqlalchemy import ColumnElement, and_, delete, or_, select, update
from sqlalchemy.orm import Session

from app.accounts import limits
from app.accounts.errors import NotAvailableError, NotSignedInError
from app.accounts.limits import Client
from app.accounts.passwords import NO_PASSWORD, hash_password, is_password
from app.config import Settings
from app.database.models import (
    Account,
    AccountDevice,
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
# The frontend's terms-of-service.tsx. Increase both numbers when the terms change.
TERMS_VERSION = 2
# How long a sign-up can still be confirmed with a new link.
_PENDING = timedelta(days=7)
DEVICE_DAYS = 180
_MAX_DEVICES = 20  # per account; the oldest are forgotten


@dataclass(frozen=True)
class SignedIn:
    session: str
    device: str | None  # only if this browser was not known yet


def hash_token(token: str) -> str:
    """Enough for a long random token, unlike for a password."""
    return hashlib.sha256(token.encode()).hexdigest()


class AccountService:
    def __init__(self, session: Session, settings: Settings, jobs: JobQueue):
        self._session = session
        self._settings = settings
        self._jobs = jobs

    # Signing up

    def sign_up(
        self,
        *,
        name: str,
        email: str,
        password: str,
        terms_version: int,
        client: Client,
    ) -> None:
        """``terms_version`` is the one that the person has accepted."""
        if terms_version != TERMS_VERSION:
            raise ConflictError(
                "terms_outdated",
                "The terms have changed. Reload the page and read them again.",
            )
        attempts = self._count_email(email, client)
        with limits.uncounted_if_busy(self._session, attempts):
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
                    terms_version=terms_version,
                    terms_accepted_at=utc_now(),
                )

    def resend_confirmation(self, *, email: str, client: Client) -> None:
        self._count_email(email, client)
        with self._saving():
            self._add_email(AccountEmailKind.CONFIRM, email)

    def confirm(self, *, token: str, password: str, client: Client) -> None:
        """Create the account that the link was sent for."""
        link = self._link(AccountEmailKind.CONFIRM, token)
        account = Account(
            id=uuid.uuid4(),
            email=link.email,
            name=link.name,
            password_hash=link.password_hash,
            terms_version=link.terms_version,
            terms_accepted_at=link.terms_accepted_at,
        )
        limited = limits.confirmation_limits(token, client.address)
        attempts = limits.record(self._session, limited, limits.SIGN_IN)
        with limits.uncounted_if_busy(self._session, attempts):
            is_own = is_password(password, account.password_hash)
        if not is_own:
            raise InvalidError(
                "wrong_password",
                "This is not the password from the sign-up that this link is for. Try"
                " again, or sign up again to get a new link.",
            )
        code, message = (
            "already_confirmed",
            "This address is already confirmed. Sign in.",
        )
        with transaction(self._session, code, message):
            if find_account(self._session, account.email):
                raise ConflictError(code, message)
            self._session.add(account)
            self._delete_emails(AccountEmailKind.CONFIRM, account.email)
            limits.forget(self._session, attempts[:-1])
        logger.info("Account created id=%s", account.id)

    # Sessions

    def sign_in(self, *, email: str, password: str, client: Client) -> SignedIn:
        attempts, limited = self._count_sign_in(email, client)
        account = find_account(self._session, email)
        # Kept apart, because the account may be deleted during the work.
        account_id = account.id if account else None
        stored = account.password_hash if account else NO_PASSWORD
        self._session.rollback()  # no transaction is open during the work
        with limits.uncounted_if_busy(self._session, attempts):
            is_right = is_password(password, stored)
        if not is_right or account_id is None:
            # The same for a sign-up that is not confirmed. Anyone can sign up with any
            # address, so a different answer would tell whether it has an account.
            raise _credentials_error()

        token = secrets.token_urlsafe(32)
        now = utc_now()
        with self._saving():
            # Fails if the password was changed since it was checked.
            is_current = self._session.execute(
                update(Account)
                .where(Account.id == account_id, Account.password_hash == stored)
                .values(last_sign_in_at=now)
                .execution_options(synchronize_session=False)
            ).rowcount
            if not is_current:
                raise _credentials_error()
            delete_expired(self._session, AccountSession)
            self._session.add(
                AccountSession(
                    token_hash=hash_token(token),
                    account_id=account_id,
                    created_at=now,
                    expires_at=now + timedelta(days=self._settings.session_days),
                )
            )
            # Only failures count, except for the last limit.
            limits.forget(self._session, attempts[:-1], keys=[limited[0].key])
            is_known = self._device_of(email, client) is not None
            device = None if is_known else self._add_device(account_id)
        logger.info("Signed in account=%s", account_id)
        return SignedIn(token, device)

    def sign_out(self, token: str) -> None:
        with self._saving():
            self._session.execute(
                delete(AccountSession).where(
                    AccountSession.token_hash == hash_token(token)
                )
            )

    # Forgotten passwords

    def request_password_reset(self, *, email: str, client: Client) -> None:
        self._count_email(email, client)
        with self._saving():
            self._add_email(AccountEmailKind.RESET, email)

    def reset_password(self, *, token: str, password: str) -> str:
        """Choose a new password. This signs out everywhere.

        Return a new device. Whoever has the link owns the address, so they can sign in
        even while strangers use up its attempts.
        """
        email = self._link(AccountEmailKind.RESET, token).email
        self._session.rollback()  # no transaction is open during the work
        password_hash = hash_password(password)
        with self._saving():
            # Of simultaneous uses, only one deletes the link.
            if not self._delete_emails(
                AccountEmailKind.RESET,
                email,
                AccountEmail.token_hash == hash_token(token),
            ):
                raise _link_error()
            account = find_account(self._session, email)
            if account is None:  # deleted just now
                raise _link_error()
            account.password_hash = password_hash
            self._session.flush()
            self._delete_emails(AccountEmailKind.RESET, email)
            for table in (AccountSession, AccountDevice):
                self._session.execute(
                    delete(table).where(table.account_id == account.id)
                )
            device = self._add_device(account.id)
        logger.info("Password changed account=%s", account.id)
        return device

    # Helpers

    def _device_of(self, email: str, client: Client) -> str | None:
        """The hash of this browser's token, if the account signed in with it before."""
        if not client.device:
            return None
        return self._session.scalar(
            select(AccountDevice.token_hash)
            .join(Account, Account.id == AccountDevice.account_id)
            .where(
                AccountDevice.token_hash == hash_token(client.device),
                AccountDevice.expires_at > utc_now(),
                Account.email == email,
            )
        )

    def _add_device(self, account_id: uuid.UUID) -> str:
        known = self._session.scalars(
            select(AccountDevice.token_hash)
            .where(AccountDevice.account_id == account_id)
            .order_by(AccountDevice.created_at.desc())
        ).all()
        self._session.execute(
            delete(AccountDevice)
            .where(
                or_(
                    _has_expired(AccountDevice),
                    AccountDevice.token_hash.in_(known[_MAX_DEVICES - 1 :]),
                )
            )
            .execution_options(synchronize_session=False)
        )
        token, now = secrets.token_urlsafe(32), utc_now()
        self._session.add(
            AccountDevice(
                token_hash=hash_token(token),
                account_id=account_id,
                created_at=now,
                expires_at=now + timedelta(days=DEVICE_DAYS),
            )
        )
        return token

    def _count_sign_in(
        self, email: str, client: Client
    ) -> tuple[list[uuid.UUID], list[limits.Limit]]:
        limited = limits.sign_in_limits(
            email, client.address, self._device_of(email, client)
        )
        return limits.record(self._session, limited, limits.SIGN_IN), limited

    def _count_email(self, email: str, client: Client) -> list[uuid.UUID]:
        if self._settings.email_mode == "disabled":
            raise NotAvailableError(
                "email_not_configured",
                "Email is not set up, so accounts can't be confirmed or reset yet.",
            )
        limited = limits.email_limits(
            email, client.address, self._device_of(email, client)
        )
        return limits.record(self._session, limited, limits.EMAILS)

    def _add_email(self, kind: AccountEmailKind, email: str, **values) -> None:
        """Queue an email. Its link is only made when it is sent.

        Whether there is anything to send is decided then too. Otherwise the time that a
        request takes would tell whether the address has an account.
        """
        delete_expired(self._session, AccountEmail)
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


def _has_expired(
    table: type[AccountEmail | AccountSession | AccountDevice],
) -> ColumnElement[bool]:
    if table is AccountEmail:  # later than its link, because a new one can be sent
        return AccountEmail.created_at < utc_now() - _PENDING
    return table.expires_at <= utc_now()


def delete_expired(
    session: Session, table: type[AccountEmail | AccountSession | AccountDevice]
) -> int:
    """Delete what can't be used any more, without committing. Return how many."""
    return session.execute(
        delete(table)
        .where(_has_expired(table))
        # SQLite's times have no zone, so Python can't compare loaded records.
        .execution_options(synchronize_session=False)
    ).rowcount


def lock_account(
    session: Session, account_id: uuid.UUID, *where: ColumnElement[bool]
) -> bool:
    """Keep an account from being deleted until the transaction ends.

    Return False if there is none. A no-op UPDATE also locks on SQLite, where it makes
    every other change wait, unlike SELECT ... FOR UPDATE.
    """
    return bool(
        session.execute(
            update(Account)
            .where(Account.id == account_id, *where)
            .values(name=Account.name)
            .execution_options(synchronize_session=False)
        ).rowcount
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


def _credentials_error() -> NotSignedInError:
    return NotSignedInError(
        "wrong_credentials",
        "The email address or password is not correct, or the address is not confirmed"
        " yet.",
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
