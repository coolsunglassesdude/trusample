"""Consent to AI explanations. ``app/explanation/consent.py`` enforces it."""

from fastapi import APIRouter

from app.api.dependencies import ConsentDep, CurrentUserId
from app.api.v1.schemas import Schema, Timestamp
from app.explanation.consent import CONSENT_VERSION

router = APIRouter(prefix="/ai-consent", tags=["v1 consent"])


class ConsentInput(Schema):
    # Which text was shown, so that nobody agrees to one that they have not seen.
    version: int


class ConsentOut(Schema):
    version: int  # of the text that explanations need consent to now
    given_at: Timestamp | None  # None if this person has not agreed to that text


@router.get("")
def get_consent(user_id: CurrentUserId, consents: ConsentDep) -> ConsentOut:
    record = consents.record(user_id)
    return ConsentOut(version=CONSENT_VERSION, given_at=record and record.given_at)


@router.put("")
def give_consent(
    user_id: CurrentUserId, consents: ConsentDep, body: ConsentInput
) -> ConsentOut:
    record = consents.give(user_id, body.version)
    return ConsentOut(version=CONSENT_VERSION, given_at=record.given_at)


@router.delete("")
def withdraw_consent(user_id: CurrentUserId, consents: ConsentDep) -> ConsentOut:
    """Explanations that exist already stay."""
    consents.withdraw(user_id)
    return ConsentOut(version=CONSENT_VERSION, given_at=None)
