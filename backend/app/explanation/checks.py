"""The structure Claude must answer in, and the checks on every answer.

Claude is never asked for a severity, row or piece of evidence. Those always come from
the validation results, so an explanation cannot change them.
"""

import re
from collections.abc import Collection
from decimal import Decimal

from pydantic import BaseModel, ConfigDict, Field

_MAX_TEXT = 3000
_MAX_ITEMS = 8

# Numbers inside names such as "CO2" or "P7" are not measurements.
_NUMBER = re.compile(r"(?<![\w.,])\d+(?:,\d{3})*(?:\.\d+)?|(?<=[-/:.,_])\d+(?:\.\d+)?")
_CITATION = re.compile(r"et al\b|\bdoi\b|https?:|www\.", re.IGNORECASE)
_CLAIMED_CHANGE = re.compile(
    r"\b(?:I|we)(?:'ve| have)?(?: \w+)? (?:corrected|removed|deleted|replaced|"
    r"converted|changed|fixed|imputed|edited|cleaned)\b",
    re.IGNORECASE,
)


class ExplanationText(BaseModel):
    """What Claude writes about one issue."""

    model_config = ConfigDict(extra="forbid")

    explanation: str = Field(description="What was detected, and where.")
    implications: str = Field(
        description="Why it may matter for the analysis or interpretation."
    )
    possible_causes: list[str] = Field(
        description="Causes worth considering, each worded as a possibility."
    )
    recommendations: list[str] = Field(
        description="Practical steps for the researcher to check or consider."
    )
    uncertainty: str | None = Field(
        description="What the supplied information cannot answer; null if nothing."
    )
    source_ids: list[str] = Field(
        description="IDs of the supplied requirements and research actually used."
    )


class IssueAnswer(ExplanationText):
    issue_id: str = Field(description="Copied exactly from the issue.")


class Answer(BaseModel):
    model_config = ConfigDict(extra="forbid")

    explanations: list[IssueAnswer]


def find_problem(
    text: ExplanationText, *, supplied: str, source_ids: Collection[str]
) -> str | None:
    """Return why an explanation must not be shown, or None if it may be.

    ``supplied`` is everything that Claude was given about the study.
    """
    parts = [text.explanation, text.implications]
    parts += [*text.possible_causes, *text.recommendations]
    if text.uncertainty is not None:
        parts.append(text.uncertainty)
    if not text.recommendations or not all(part.strip() for part in parts):
        return "incomplete"
    if (
        max(len(part) for part in parts) > _MAX_TEXT
        or max(len(text.possible_causes), len(text.recommendations)) > _MAX_ITEMS
    ):
        return "too_long"
    if not set(text.source_ids) <= set(source_ids):
        return "unknown_source"
    whole = "\n".join(parts)
    given = _numbers(supplied)
    if not all(_is_supplied(number, given) for number in _numbers(whole)):
        return "unknown_number"
    known = supplied.casefold()
    if any(m.group().casefold() not in known for m in _CITATION.finditer(whole)):
        return "unknown_citation"
    if _CLAIMED_CHANGE.search(whole):
        return "claimed_change"
    return None


def _is_supplied(number: Decimal, given: set[Decimal]) -> bool:
    """Whether a number was supplied, exactly or before rounding it."""
    if number in given:
        return True
    unit = Decimal(1).scaleb(number.as_tuple().exponent)
    return any(abs(other - number) * 2 <= unit for other in given)


def _numbers(text: str) -> set[Decimal]:
    return {Decimal(number.replace(",", "")) for number in _NUMBER.findall(text)}
