"""Turns what was found in a methodology document into statements to review.

The search finds single facts. A researcher reviews short statements instead, so facts of
one kind from one place are written as one, in words that ``statements.py`` understands.
"""

from collections.abc import Iterable, Iterator
from dataclasses import dataclass
from itertools import groupby

from app.database.models import DocumentPassage, RequirementKind, RequirementType
from app.documents.statements import capitalize
from app.project_brain.candidates import Candidate, find_candidates

MAX_STATEMENT_CHARACTERS = 300  # as in the frontend


@dataclass(frozen=True)
class Suggestion:
    kind: RequirementType
    statement: str
    source: str


def suggest_requirements(passages: Iterable[DocumentPassage]) -> list[Suggestion]:
    """In document order. The same statement is suggested once."""
    candidates = find_candidates(passages).candidates
    found: dict[tuple, Suggestion] = {}
    for (page, section), group in groupby(candidates, lambda c: (c.page, c.section)):
        source = describe_source(page, section)
        for kind, statement in _statements(list(group)):
            suggestion = Suggestion(kind, capitalize(statement), source)
            if len(suggestion.statement) <= MAX_STATEMENT_CHARACTERS:
                found.setdefault((kind, suggestion.statement.casefold()), suggestion)
    return list(found.values())


def describe_source(page: int | None, section: str | None) -> str:
    """Never empty: without a source, the frontend shows "Added by you"."""
    parts = [f"Page {page}" if page else None, section]
    return ", ".join(part for part in parts if part) or "Document text"


def _statements(candidates: list[Candidate]) -> Iterator[tuple[RequirementType, str]]:
    def of(kind: RequirementKind) -> list[Candidate]:
        return [c for c in candidates if c.kind is kind]

    for item in of(RequirementKind.SAMPLE_SIZE):
        count, group = item.value["count"], item.value["group"]
        text = f"{count} in the {group} group" if group else f"Sample size of {count}"
        yield RequirementType.SAMPLE_SIZE, text

    variables = [c.value for c in of(RequirementKind.VARIABLE)]
    names = [v["name"] for v in variables]
    for text in _written(names):
        yield RequirementType.REQUIRED_VARIABLES, text

    for _, same in groupby(of(RequirementKind.GROUP), lambda c: c.quote):
        for text in _written([c.value["name"] for c in same]):
            yield RequirementType.GROUPS_CONDITIONS, text

    intervals = of(RequirementKind.MEASUREMENT_INTERVAL)
    for _, same in groupby(intervals, lambda c: (c.quote, _how_often(c.value))):
        items = list(same)
        how_often = _how_often(items[0].value)
        names = [c.value["variable"] for c in items if c.value["variable"]]
        if not names:
            yield RequirementType.MEASUREMENT_FREQUENCY, how_often
        for text in _written(names, ending=f" {how_often}"):
            yield RequirementType.MEASUREMENT_FREQUENCY, text

    for item in of(RequirementKind.DURATION):
        yield RequirementType.EXPERIMENT_DURATION, _time(**item.value)

    units = [f"{v['name']} in {v['unit']}" for v in variables if v["unit"]]
    for text in _written(units):
        yield RequirementType.MEASUREMENT_UNITS, text

    for item in of(RequirementKind.EXPECTED_RANGE):
        yield RequirementType.EXPECTED_RANGES, _range(**item.value)


def _written(items: list[str], ending: str = "") -> Iterator[str]:
    """One statement about all items, or several if it would be too long."""
    if not items:
        return
    text = _join(items) + ending
    if len(text) <= MAX_STATEMENT_CHARACTERS or len(items) == 1:
        yield text
        return
    middle = len(items) // 2
    yield from _written(items[:middle], ending)
    yield from _written(items[middle:], ending)


def _join(names: list[str]) -> str:
    return " and ".join(filter(None, [", ".join(names[:-1]), names[-1]]))


def _time(amount: float, unit: str) -> str:
    return f"{amount:g} {unit}" if amount == 1 else f"{amount:g} {unit}s"


def _how_often(value: dict) -> str:
    every, unit, tolerance = value["every"], value["unit"], value["tolerance"]
    text = f"every {unit}" if every == 1 else f"every {_time(every, unit)}"
    return text if tolerance is None else f"{text} ± {_time(tolerance, unit)}"


def _range(variable: str, min: float | None, max: float | None, unit: str | None) -> str:
    if min is None:
        text = f"{variable} at most {_plain(max)}"
    elif max is None:
        text = f"{variable} at least {_plain(min)}"
    else:
        text = f"{variable} between {_plain(min)} and {_plain(max)}"
    return f"{text} {unit}" if unit else text


def _plain(number: float) -> str:
    return str(int(number)) if number == int(number) else str(number)
