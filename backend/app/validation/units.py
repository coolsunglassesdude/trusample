"""Compares units. It only describes a conversion; it never applies one."""

from app.dataset.matching import same_unit

# Each unit's size, as a multiple of its family's first unit.
_FAMILIES: tuple[dict[str, float], ...] = (
    {"m": 1, "km": 1e3, "dm": 1e-1, "cm": 1e-2, "mm": 1e-3, "µm": 1e-6, "nm": 1e-9},
    {"g": 1, "kg": 1e3, "mg": 1e-3, "µg": 1e-6, "ng": 1e-9},
    {"L": 1, "dL": 1e-1, "mL": 1e-3, "µL": 1e-6},
    {"s": 1, "min": 60, "h": 3600, "day": 86400, "week": 604800},
    {"M": 1, "mM": 1e-3, "µM": 1e-6, "nM": 1e-9},
)
_OTHER_NAMES = {
    "metre": "m", "meter": "m", "kilometre": "km", "kilometer": "km",
    "centimetre": "cm", "centimeter": "cm", "millimetre": "mm", "millimeter": "mm",
    "micrometre": "µm", "micrometer": "µm", "um": "µm",
    "gram": "g", "kilogram": "kg", "milligram": "mg", "microgram": "µg", "ug": "µg",
    "l": "L", "dl": "dL", "ml": "mL", "ul": "µL", "µl": "µL", "litre": "L", "liter": "L",
    "millilitre": "mL", "milliliter": "mL",
    "sec": "s", "second": "s", "minute": "min", "hr": "h", "hour": "h", "d": "day",
    "uM": "µM",
}  # fmt: skip


def _standard(unit: str) -> str:
    unit = " ".join(unit.replace("μ", "µ").split())  # two look-alike characters
    for name in (unit, unit.lower() if len(unit) > 2 else unit):
        for form in (name, name.removesuffix("s") if len(name) > 2 else name):
            if form in _OTHER_NAMES:
                return _OTHER_NAMES[form]
            if any(form in family for family in _FAMILIES):
                return form
    return unit


def equivalent(first: str, second: str) -> bool:
    """Whether these are the same unit, such as "cm" and "centimetres"."""
    return same_unit(_standard(first), _standard(second))


def possible_conversion(first: str, second: str) -> str | None:
    """Describe how the units relate, such as "1 mm = 0.1 cm"."""
    one, two = _standard(first), _standard(second)
    for family in _FAMILIES:
        if one in family and two in family:
            return f"1 {one} = {family[one] / family[two]:.6g} {two}"
    return None
