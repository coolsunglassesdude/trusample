"""Who has agreed that Anthropic processes what they ask to have explained.

Nothing may be sent to Claude without a ``Consent``, and only this module makes one. It is
asked for when findings are requested, and again right before each request to Claude, because
it can be withdrawn at any time.
"""

import logging
import uuid
from dataclasses import dataclass
from datetime import datetime

from sqlalchemy import ColumnElement, select, update
from sqlalchemy.orm import Session

from app.accounts.errors import NotAllowedError, NotSignedInError
from app.accounts.service import lock_account
from app.database.models import AiConsent, utc_now
from app.project_brain.errors import ConflictError
from app.project_brain.transactions import transaction

logger = logging.getLogger(__name__)

# The text that people agree to is the frontend's ai-disclosure.tsx. Increase both numbers
# when something new is sent, or it goes to someone else. Everyone is then asked again.
CONSENT_VERSION = 1


@dataclass(frozen=True)
class Consent:
    """Someone's consent to the current text, as it was found just now."""

    user_id: str


class ConsentService:
    def __init__(self, session: Session, *, needs_account: bool = True):
        """``needs_account`` is False for the made-up users of local development."""
        self._session = session
        self._needs_account = needs_account

    def record(self, user_id: str) -> AiConsent | None:
        return self._session.scalar(select(AiConsent).where(*_is_valid(user_id)))

    def require(self, user_id: str) -> Consent:
        """Call it in the transaction that saves what depends on it.

        A no-op UPDATE, so that it can't be withdrawn until the transaction ends.
        """
        if not self._lock(*_is_valid(user_id)):
            raise NotAllowedError(
                "ai_consent_required",
                "Nothing was sent to Anthropic, because you have not agreed to it. Agree "
                "first to use AI explanations.",
            )
        return Consent(user_id)

    def find_since(self, user_id: str, requested_at: datetime) -> Consent | None:
        """The consent that was in force then, if it still is. Otherwise like ``require``.

        If it was withdrawn and given again, what was requested before stays withdrawn.
        """
        is_given = self._lock(*_is_valid(user_id), AiConsent.given_at <= requested_at)
        return Consent(user_id) if is_given else None

    def _lock(self, *where: ColumnElement[bool]) -> bool:
        return bool(
            self._session.execute(
                update(AiConsent)
                .where(*where)
                .values(version=AiConsent.version)
                .execution_options(synchronize_session=False)
            ).rowcount
        )

    def give(self, user_id: str, version: int) -> AiConsent:
        """``version`` is the text that the person has read. Doing it twice is harmless."""
        if version != CONSENT_VERSION:
            raise ConflictError(
                "consent_outdated",
                "This information has changed. Reload the page and read it again.",
            )
        with self._saving():
            # Nobody could withdraw it if the account was deleted meanwhile.
            if self._needs_account and not lock_account(
                self._session, uuid.UUID(user_id)
            ):
                raise NotSignedInError("not_authenticated", "Sign-in is required.")
            record = self.record(user_id)
            if record is None:
                self._end(user_id)
                record = AiConsent(user_id=user_id, version=version, given_at=utc_now())
                self._session.add(record)
                logger.info("AI consent given user=%s version=%d", user_id, version)
        return record

    def withdraw(self, user_id: str) -> None:
        """Findings that are still waiting are then not sent. Doing it twice is harmless."""
        with self._saving():
            if self._end(user_id):
                logger.info("AI consent withdrawn user=%s", user_id)

    def _end(self, user_id: str) -> int:
        return self._session.execute(
            update(AiConsent)
            .where(AiConsent.user_id == user_id, AiConsent.ended_at.is_(None))
            .values(ended_at=utc_now())
            .execution_options(synchronize_session=False)
        ).rowcount

    def _saving(self):
        return transaction(
            self._session, "edit_conflict", "Something changed meanwhile. Try again."
        )


def _is_valid(user_id: str) -> tuple:
    return (
        AiConsent.user_id == user_id,
        AiConsent.version == CONSENT_VERSION,
        AiConsent.ended_at.is_(None),
    )
