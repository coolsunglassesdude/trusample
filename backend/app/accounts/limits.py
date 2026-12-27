"""Stops anyone from guessing passwords or flooding an address with emails."""

import hashlib
import ipaddress
import uuid
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import timedelta

from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from app.accounts.errors import TooManyAttemptsError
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


def sign_in_limits(email: str, address: str) -> list[Limit]:
    """Failed attempts. The strictest is per person and place, because a stranger could
    otherwise lock someone out."""
    return [
        Limit(_key("sign-in", email, address), 10),
        Limit(_key("sign-in", email), 50),
        Limit(_key("sign-in-from", address), 100),
    ]


def email_limits(email: str, address: str) -> list[Limit]:
    return [
        Limit(_key("email", email), 5),
        Limit(_key("email-from", address), 50),
    ]


def record(
    session: Session, limits: Sequence[Limit], window: Window
) -> list[uuid.UUID]:
    """Count this attempt, or refuse it. Commits. Returns the IDs of what was added."""
    session.execute(
        delete(AccountAttempt)
        .where(AccountAttempt.created_at < utc_now() - _KEPT)
        .execution_options(synchronize_session=False)
    )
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
