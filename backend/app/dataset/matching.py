"""Suggests what dataset columns mean, from their names.

Suggestions are only a starting point: a researcher must confirm every one. When
two answers are equally good, nothing is suggested.
"""

import re
import unicodedata
from collections import defaultdict
from collections.abc import Collection, Sequence
from dataclasses import dataclass
from difflib import SequenceMatcher
from enum import Enum

from app.database.models import ColumnRole
from app.dataset.inspection import ColumnProfile, split_unit
from app.dataset.values import Kind

_SIMILAR = 0.8
_WORD = re.compile(r"[^\W_]+")
_CAMEL_CASE = re.compile(r"(?<=[a-z]{2})(?=[A-Z])")  # leaves "pH" alone
_SEPARATORS = re.compile(r"[\s_-]+")
_ROLE_WORDS = {
    ColumnRole.TIMESTAMP: {"date", "time", "timestamp", "datetime"},
    ColumnRole.SAMPLE_ID: {"id", "sample", "subject", "specimen", "participant"},
    ColumnRole.GROUP: {"group", "treatment", "condition"},
}


class Basis(str, Enum):
    PREVIOUS_DATASET = "previous_dataset"  # confirmed for the dataset this replaces
    SAME_NAME = "same_name"
    SIMILAR_NAME = "similar_name"
    TYPICAL_COLUMN = "typical_column"  # looks like an ID, group or date column


@dataclass(frozen=True)
class Variable:
    """A variable required by the active methodology."""

    name: str
    unit: str | None
    required: bool


@dataclass(frozen=True)
class Suggestion:
    role: ColumnRole
    variable: str | None
    unit: str | None
    basis: Basis

    @property
    def uncertain(self) -> bool:
        return self.basis in (Basis.SIMILAR_NAME, Basis.TYPICAL_COLUMN)


def same_unit(first: str | None, second: str | None) -> bool:
    """Compare units as written. Case matters: mM is not MM."""
    return _plain(first or "") == _plain(second or "")


def suggest(
    columns: Sequence[ColumnProfile],
    variables: Sequence[Variable],
    taken_roles: Collection[ColumnRole],
) -> dict[int, Suggestion]:
    """Return suggestions by column position."""
    matches = _match_variables(columns, variables)
    roles = _match_roles(columns, taken_roles)
    suggestions = {}
    for column in columns:
        role = roles.get(column.position)
        if match := matches.get(column.position):
            variable, unit, basis = match
            suggestions[column.position] = Suggestion(
                role or ColumnRole.VARIABLE,
                variable.name,
                unit,
                Basis.TYPICAL_COLUMN if role and basis is Basis.SAME_NAME else basis,
            )
        elif role:
            suggestions[column.position] = Suggestion(
                role, None, None, Basis.TYPICAL_COLUMN
            )
    return suggestions


def _match_variables(
    columns: Sequence[ColumnProfile], variables: Sequence[Variable]
) -> dict[int, tuple[Variable, str | None, Basis]]:
    scores: dict[tuple[int, int], float] = {}
    units: dict[tuple[int, int], str | None] = {}
    variable_words = [_words(variable.name) for variable in variables]
    for column in columns:
        base, bracketed_unit = split_unit(column.name)
        plain_words = _words(base)
        for index, variable in enumerate(variables):
            words, unit = plain_words, bracketed_unit
            if unit is None and _ends_with_unit(base, variable.unit):
                words, unit = _words(_drop_last_word(base)), variable.unit
            score = _similarity(words, variable_words[index])
            if score >= _SIMILAR:
                scores[column.position, index] = score
                units[column.position, index] = unit

    column_scores, variable_scores = defaultdict(list), defaultdict(list)
    for (position, index), score in scores.items():
        column_scores[position].append(score)
        variable_scores[index].append(score)
    result = {}
    for (position, index), score in scores.items():
        # It must be the single best match for both the column and the variable.
        if all(
            max(rivals) == score and rivals.count(score) == 1
            for rivals in (column_scores[position], variable_scores[index])
        ):
            basis = Basis.SAME_NAME if score == 1 else Basis.SIMILAR_NAME
            result[position] = (variables[index], units[position, index], basis)
    return result


def _match_roles(
    columns: Sequence[ColumnProfile], taken: Collection[ColumnRole]
) -> dict[int, ColumnRole]:
    found: dict[ColumnRole, list[int]] = {role: [] for role in _ROLE_WORDS}
    for column in columns:
        words = _words(split_unit(column.name)[0])
        filled = sum(column.value_counts.values())
        if filled and column.value_counts[Kind.DATE] == filled:
            found[ColumnRole.TIMESTAMP].append(column.position)
            continue
        for role, typical in _ROLE_WORDS.items():
            if words and words[-1] in typical:
                found[role].append(column.position)
                break
    return {
        positions[0]: role
        for role, positions in found.items()
        if len(positions) == 1 and role not in taken
    }


def _similarity(first: tuple[str, ...], second: tuple[str, ...]) -> float:
    """1 means the same words; below ``_SIMILAR`` means unrelated."""
    if not first or not second:
        return 0
    if first == second:
        return 1
    if _numbered(first) != _numbered(second):
        return 0  # "Height 1" and "Height 2" are different things
    contained = set(first) <= set(second) or set(second) <= set(first)
    one, two = " ".join(first), " ".join(second)
    ratio = 0
    # Skip the slow comparison when the lengths alone rule out a match.
    if 2 * min(len(one), len(two)) >= _SIMILAR * (len(one) + len(two)):
        matcher = SequenceMatcher(None, one, two, autojunk=False)
        if matcher.quick_ratio() >= _SIMILAR:
            ratio = matcher.ratio()
    return min(max(ratio, _SIMILAR if contained else 0), 0.99)


def _numbered(words: tuple[str, ...]) -> set[str]:
    return {word for word in words if any(c.isdigit() for c in word)}


def _plain(text: str) -> str:
    # Unifies look-alike characters, such as the two forms of the micro sign.
    return unicodedata.normalize("NFKC", text).strip()


def _words(name: str) -> tuple[str, ...]:
    spaced = _CAMEL_CASE.sub(" ", _plain(name))
    return tuple(_WORD.findall(spaced.casefold()))


def _ends_with_unit(name: str, unit: str | None) -> bool:
    parts = _SEPARATORS.split(_plain(name))
    return bool(unit) and len(parts) > 1 and parts[-1] == _plain(unit)


def _drop_last_word(name: str) -> str:
    return " ".join(_SEPARATORS.split(_plain(name))[:-1])
