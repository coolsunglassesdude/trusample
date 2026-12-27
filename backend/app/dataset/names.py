"""What the names of columns say, read just as the frontend does."""

import re
from collections.abc import Sequence

from app.dataset.inspection import split_unit
from app.project_brain.wording import UNIT

# Endings that name a unit, longest first so that "kg ha" wins over "ha".
_ENDINGS = (
    ("kg ha", "kg/ha"),
    ("t ha", "t/ha"),
    ("mg kg", "mg/kg"),
    ("mg l", "mg/L"),
    ("g l", "g/L"),
    ("percent", "%"),
    ("pct", "%"),
    ("%", "%"),
    ("psu", "PSU"),
    ("ntu", "NTU"),
    ("mm", "mm"),
    ("cm", "cm"),
    ("kg", "kg"),
    ("mg", "mg"),
    ("ml", "mL"),
    ("g", "g"),
)


def display_names(names: Sequence[str | None]) -> list[str]:
    """A different name for every column, so that a name is enough to find it."""
    shown: list[str] = []
    for position, name in enumerate(names, start=1):
        base = unique = (name or "").strip() or f"Column {position}"
        copy = 1
        while unique in shown:
            copy += 1
            unique = f"{base} ({copy})"
        shown.append(unique)
    return shown


def detect_unit(name: str) -> str | None:
    """The unit in "Height (cm)" or "grain_yield_t_ha". Nothing is converted."""
    written = split_unit(name)[1]
    if written and re.fullmatch(UNIT, written):
        return written
    simple = re.sub(r"(?:[^\w%]|_)+", " ", name.lower()).strip()
    return next((unit for end, unit in _ENDINGS if simple.endswith(f" {end}")), None)
