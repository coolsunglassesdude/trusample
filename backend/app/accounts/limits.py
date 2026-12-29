"""Stops anyone from guessing passwords or flooding an address with emails."""

import hashlib
import ipaddress
import uuid
from collections.abc import Collection, Iterator, Sequence
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import timedelta

from sqlalchemy import delete, func, or_, select
from sqlalchemy.orm import Session

from app.accounts.errors import NotAvailableError, TooManyAttemptsError
from app.database.models import AccountAttempt, utc_now

_KEPT = timedelta(hours=1)  # the longest window


@dataclass(frozen=True)
class Limit:
    key: str
    count: int


@dataclass(frozen=True)
class Window:
    minutes: int

    @property
    def start(self):
        return utc_now() - timedelta(minutes=self.minutes)


SIGN_IN = Window(15)
EMAILS = Window(60)


@dataclass(frozen=True)
class Client:
    """Who sends a request, as far as that can be told without a session."""

    address: str
    # From the cookie of a browser that signed in before; see AccountDevice.
    device: str | None = None


def sign_in_limits(email: str, address: str, device: str | None) -> list[Limit]:
    """Failed attempts, and last all attempts.

    ``device`` is a browser that this account signed in with before. It has limits of its
    own, because a stranger could otherwise lock the account's owner out.
    """
    if device:
        return [
            Limit(_key("sign-in-with", device), 10),
            Limit(_key("any-sign-in-with", device), 30),
        ]
    return [
        Limit(_key("sign-in", email, address), 10),
        Limit(_key("sign-in", email), 50),
        Limit(_key("sign-in-from", address), 100),
        Limit(_key("any-sign-in-from", address), 200),
    ]


def confirmation_limits(token: str, address: str) -> list[Limit]:
    """Per link, so that failed sign-ins of strangers don't count here."""
    return [
        Limit(_key("confirm", token), 10),
        Limit(_key("any-sign-in-from", address), 200),
    ]


def deletion_limits(user_id: str) -> list[Limit]:
    """Whoever uses an open browser of someone else must not guess the password."""
    return [Limit(_key("delete-account", user_id), 10)]


def email_limits(email: str, address: str, device: str | None) -> list[Limit]:
    if device:
        return [Limit(_key("email-with", device), 5)]
    return [
        Limit(_key("email", email, address), 5),
        Limit(_key("email", email), 20),
        Limit(_key("email-from", address), 50),
    ]


def record(
    session: Session, limits: Sequence[Limit], window: Window
) -> list[uuid.UUID]:
    """Count this attempt, or refuse it. Commits. Returns the IDs of what was added."""
    delete_old_attempts(session)
    # Added before counting, so that simultaneous attempts see each other.
    added = [AccountAttempt(id=uuid.uuid4(), key=limit.key) for limit in limits]
    session.add_all(added)
    session.commit()
    ids = [attempt.id for attempt in added]
    for limit in limits:
        count = session.scalar(
            select(func.count())
            .select_from(AccountAttempt)
            .where(
                AccountAttempt.key == limit.key,
                AccountAttempt.created_at >= window.start,
            )
        )
        if count > limit.count:
            session.execute(delete(AccountAttempt).where(AccountAttempt.id.in_(ids)))
            session.commit()
            raise TooManyAttemptsError(
                "too_many_attempts",
                f"Too many attempts. Try again in {window.minutes} minutes.",
            )
    session.rollback()  # ends the reading
    return ids


def forget(
    session: Session, ids: Collection[uuid.UUID] = (), keys: Collection[str] = ()
) -> None:
    """Without committing."""
    session.execute(
        delete(AccountAttempt)
        .where(or_(AccountAttempt.id.in_(ids), AccountAttempt.key.in_(keys)))
        .execution_options(synchronize_session=False)
    )


@contextmanager
def uncounted_if_busy(
    session: Session, attempts: Collection[uuid.UUID]
) -> Iterator[None]:
    """Forget the attempts if the password could not be checked at all."""
    try:
        yield
    except NotAvailableError:
        forget(session, attempts)
        session.commit()
        raise


def delete_old_attempts(session: Session) -> int:
    """Delete what no limit counts any more, without committing."""
    return session.execute(
        delete(AccountAttempt)
        .where(AccountAttempt.created_at < utc_now() - _KEPT)
        .execution_options(synchronize_session=False)
    ).rowcount


def _key(*parts: str) -> str:
    return hashlib.sha256("\n".join(parts).encode()).hexdigest()


def network_of(host: str | None) -> str:
    """The address, or for IPv6 the network, which one person can have entirely."""
    try:
        address = ipaddress.ip_address(host or "")
    except ValueError:
        return "unknown"
    if address.version == 6 and address.ipv4_mapped is None:
        return str(ipaddress.ip_network((address, 64), strict=False))
    return str(address)
