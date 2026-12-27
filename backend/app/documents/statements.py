"""Works out what a requirement written in words asks for, with fixed rules only.

A researcher confirms the words, so the words alone decide what is checked. A statement
that could mean several things gives None. It must then be reported as not checked, and
never as met.
"""

import re
from collections.abc import Callable

from app.database.models import RequirementType
from app.project_brain.candidates import GENERIC_NAME
from app.project_brain.wording import (
    DECIMAL,
    FREQUENCY,
    MEASURE_UNIT,
    NUMBER,
    TIME,
    compile_pattern,
    to_interval,
    to_number,
    to_time_unit,
)

_MAX_NAME_WORDS = 6

_ANY_NUMBER = re.compile(rf"(?<![\w.,−–-]){NUMBER}", re.IGNORECASE)
_AT_LEAST = compile_pattern(r"\bat least\b|\b(?:a )?minimum(?: of)?\b|≥")
# These change what a number or a list means, in ways that are not read.
_UNCLEAR = compile_pattern(
    r"\b(?:at most|up to|no more than|no fewer than|not|no|without|fewer than|less than|"
    r"more than|over|under|about|around|approximately|approx|roughly|circa|ca|between|"
    r"or more|or fewer|or less|maximum|max|except|unless|excluding|if|either|optional(?:ly)?|"
    r"until|then|twice|times)\b|[~≈<>≤±]"
)
# "2-4 plants", "50% of plots" and "5 g samples" are not counts.
_NOT_A_COUNT = compile_pattern(rf" ?(?:[-−–/]|to \d|or \d|x \d|×|{MEASURE_UNIT}|(?:{TIME})\b)")

# Symbols are case-sensitive: mM is not mm.
_SYMBOL = (
    r"(?:[µμnmckdMGh]?(?:g|m|l|L|M|mol|Pa|bar|V|A|W|J|N|Hz|s|S|T|eV|cal|Da|bp|U|IU)"
    r"|t|ha|min|h|d|K|°\s?[CF]|%|‰|rpm|bpm|cpm|ppm|ppb|ppt|PSU|psu|NTU|ntu|mmHg|lux|lx|lm|"
    r"dB|Ω|plants?|cells?|CFU)(?:[²³]|\^?-?[1-4]|⁻[¹²³])?"
)
_WORD_UNIT = (
    r"(?i:(?:milli|centi|kilo|micro|nano)?(?:met(?:re|er)|gram|lit(?:re|er)|mole?)s?|"
    r"seconds?|minutes?|hours?|days?|weeks?|months?|years?|"
    r"hectares?|tonn?es?|percent|degrees(?: (?:Celsius|Fahrenheit))?)"
)
_UNIT = rf"(?:{_WORD_UNIT}|{_SYMBOL}(?:(?:\s?[/·]\s?|\s){_SYMBOL}){{0,3}})(?![\w/])"


def interpret(kind: RequirementType, statement: str) -> dict | None:
    text = statement.strip().rstrip(".").rstrip()
    return _READERS[kind](text) if text else None


def list_variables(statement: str) -> list[str]:
    """Reads "Plot, block and grain yield" as three names, just as the frontend does."""
    names = [capitalize(name) for name in _split(statement.strip().rstrip("."))]
    return list(dict.fromkeys(names))


def capitalize(text: str) -> str:
    """Start with a capital, but leave names such as pH and mRNA alone."""
    first = text.split(maxsplit=1)[0]
    return text if first != first.lower() else text[0].upper() + text[1:]


def _split(text: str) -> list[str]:
    parts = re.split(r"[,;\n]|\band\b", text, flags=re.IGNORECASE)
    return [" ".join(part.split()) for part in parts if part.strip()]


def _is_name(text: str) -> bool:
    return len(text.split()) <= _MAX_NAME_WORDS and bool(re.search(r"[^\W\d_]", text))


# Sample size


_PER = compile_pattern(r"\b(?:(?:in|from|on|at|for) )?(?:per|each|every) (?P<per>[^,;]+)$")
_IN_GROUP = compile_pattern(r"^in the (?P<group>[^,;]+?) group$")


def _sample_size(text: str) -> dict | None:
    # "48 larvae: 24 from each of two clutches" explains the number after the colon.
    head = re.split(r"[:(]", text, maxsplit=1)[0].strip()
    is_minimum = bool(_AT_LEAST.search(head))
    head = _AT_LEAST.sub(" ", head)
    numbers = list(_ANY_NUMBER.finditer(head))
    if len(numbers) != 1 or _UNCLEAR.search(head):
        return None
    [number] = numbers
    count = to_number(number[0])
    if not isinstance(count, int) or count == 0:
        return None
    before, rest = head[: number.start()].strip(), head[number.end() :]
    if _NOT_A_COUNT.match(rest) or not re.fullmatch(
        r"(?:n\s*=|(?:the )?(?:total )?sample size(?: of| is|:| =)?|a total of|total(?: of)?)?",
        before,
        re.IGNORECASE,
    ):
        return None
    rest = rest.strip(" ,")
    group = _IN_GROUP.search(rest)
    per = _PER.search(rest)
    if per:
        rest = rest[: per.start()].strip()
    return {
        "count": count,
        "of": None if group else rest or None,
        "per": per["per"].strip() if per else None,
        "group": group["group"] if group else None,
        "is_minimum": is_minimum,
    }


# Variables


def _required_variables(text: str) -> dict | None:
    names = list_variables(text)
    return {"variables": names} if names and all(map(_is_name, names)) else None


# Groups and conditions


_LEVELS = re.compile(
    rf"(?P<factor>[^\d:]+?)\s+(?:of|at|:)\s+(?P<levels>{DECIMAL}(?:(?:\s*,\s*(?:and\s+)?"
    rf"|\s+and\s+){DECIMAL})+)\s*(?P<unit>{_UNIT})?"
)
_COUNTED_GROUPS = re.compile(rf"(?P<n>{NUMBER})\s+[^\d]+", re.IGNORECASE)
_GROUP_NOUN = re.compile(
    r"\s+(?:groups?|conditions?|treatments?|phases?|arms?|films?)$", re.IGNORECASE
)


def _groups_conditions(text: str) -> dict | None:
    if _UNCLEAR.search(text):
        return None
    found = {"groups": [], "count": None, "factor": None, "unit": None}
    if levels := _LEVELS.fullmatch(text):
        return found | {
            "groups": re.findall(DECIMAL, levels["levels"]),
            "factor": levels["factor"].strip(),
            "unit": levels["unit"],
        }
    head, _, listed = text.partition(":")
    if listed:
        # "Two groups: control and treated"
        stated = _COUNTED_GROUPS.fullmatch(head.strip())
        groups = _group_names(listed)
        count = to_number(stated["n"]) if stated else None
        if not groups or (count is not None and count != len(groups)):
            return None
        return found | {"groups": groups, "count": count}
    counted = [_COUNTED_GROUPS.fullmatch(part) for part in _split(text)]
    if counted and all(counted):
        # "Six concentrations and one control" says how many, but not their names.
        count = sum(to_number(part["n"]) for part in counted)
        return found | {"count": count} if isinstance(count, int) and count else None
    groups = _group_names(text)
    return found | {"groups": groups} if groups else None


def _group_names(text: str) -> list[str]:
    text = re.sub(r"^\s*alternating\s+", "", text, flags=re.IGNORECASE)
    names = [_GROUP_NOUN.sub("", name) for name in _split(text)]
    # "Control and five treatments" does not name the five.
    is_clear = all(_is_name(name) and not _ANY_NUMBER.match(name) for name in names)
    return list(dict.fromkeys(names)) if is_clear else []


# Frequency and duration


_ONE_PER = compile_pattern(
    r"\b(?:one|1|a single) (?:[a-z][\w-]* ){1,3}(?:per|a|each|every) "
    r"(?P<unit>second|minute|hour|day|week|month|year)\b"
)
_ONCE_PER = compile_pattern(r"\bonce (?:a|per|every) (?P<unit>second|minute)\b")
_MEASURED = compile_pattern(
    r"(?:^|\s)(?:(?:is|are|was|were|will be|must be|should be) )?"
    r"(?:measured|recorded|monitored|sampled|collected|taken|observed|weighed|logged|assessed)?$"
)


def _measurement_frequency(text: str) -> dict | None:
    # "± 1 day" is the only number after the frequency that is read.
    if _UNCLEAR.search(text.replace("±", " ")):
        return None
    one_per = [*_ONE_PER.finditer(text)]
    simple = [*_ONCE_PER.finditer(text), *one_per]
    # "One survey every month" is found by both patterns.
    usual = [
        match
        for match in FREQUENCY.finditer(text)
        if not any(s.start() < match.end() and match.start() < s.end() for s in simple)
    ]
    if len(simple) + len(usual) != 1:
        return None
    if simple:
        [match] = simple
        interval = {"every": 1, "unit": match["unit"].lower()}
    else:
        [match] = usual
        interval = to_interval(text, match)
    if not interval["every"]:
        return None
    if "±" in text and "tolerance" not in interval:
        return None  # such as days for an interval in weeks
    head = "" if one_per else _MEASURED.sub("", text[: match.start()].strip())
    names = [name for name in list_variables(head) if not GENERIC_NAME.fullmatch(name)]
    if not all(map(_is_name, names)):
        return None
    return {"tolerance": None, **interval, "variables": names}


_AMOUNT_OF_TIME = re.compile(rf"(?P<n>{NUMBER})[-\s]*(?P<unit>{TIME})\b", re.IGNORECASE)


def _experiment_duration(text: str) -> dict | None:
    is_minimum = bool(_AT_LEAST.search(text))
    text = _AT_LEAST.sub(" ", text)
    numbers = list(_ANY_NUMBER.finditer(text))
    if len(numbers) != 1 or _UNCLEAR.search(text):
        return None
    amount = _AMOUNT_OF_TIME.match(text, numbers[0].start())
    if not amount or not to_number(amount["n"]):
        return None
    return {
        "amount": to_number(amount["n"]),
        "unit": to_time_unit(amount["unit"]),
        "is_minimum": is_minimum,
    }


# Units and ranges


_NAME_AND_UNIT = re.compile(
    rf"(?P<name>.+?)\s*(?:\s(?:measured\s+|recorded\s+)?in\s+(?P<unit>{_UNIT})"
    rf"|\((?P<unit2>{_UNIT})\))"
)


def _measurement_units(text: str) -> dict | None:
    units = []
    for part in _split(text):
        match = _NAME_AND_UNIT.fullmatch(part)
        # In "pH and yield in t/ha", nobody can tell whether both have the unit.
        if not match or not _is_name(match["name"]):
            return None
        unit = match["unit"] or match["unit2"]
        units.append({"variable": capitalize(match["name"]), "unit": unit})
    return {"units": units} if units else None


_SUBJECT = r"(?P<name>[^\d:]+?)\s*:?"
_IS = r"(?:\s+(?:is|are|must be|should be|must remain|should remain|must|should))?"
_AFTER = r"(?P<after>(?:\s+[^\d,;]+)?)"
_FROM_TO = re.compile(
    rf"{_SUBJECT}{_IS}\s+(?:(?:between|from|within|of|in the range of)\s+)?"
    rf"(?P<min>{DECIMAL})\s*(?P<unit1>{_UNIT})?\s*(?:and|to|[-−–])\s*"
    rf"(?P<max>{DECIMAL})\s*(?P<unit>{_UNIT})?{_AFTER}"
)
_ONE_LIMIT = re.compile(
    rf"{_SUBJECT}{_IS}\s+(?:(?P<low>(?:be\s+)?at least|≥|no less than)"
    rf"|(?P<high>(?:be\s+)?at most|≤|no more than|not exceed))\s*"
    rf"(?P<n>{DECIMAL})\s*(?P<unit>{_UNIT})?{_AFTER}"
)


def _expected_ranges(text: str) -> dict | None:
    parts = [" ".join(part.split()) for part in re.split(r"[;\n]", text)]
    ranges = [_range(part) for part in parts if part]
    return {"ranges": ranges} if ranges and all(ranges) else None


def _range(text: str) -> dict | None:
    match = _FROM_TO.fullmatch(text) or _ONE_LIMIT.fullmatch(text)
    if not match or not _is_name(match["name"]) or _UNCLEAR.search(match["name"]):
        return None
    if _UNCLEAR.search(match["after"]) or re.search(r"\b(?:and|or)\b", match["after"]):
        return None
    groups = match.groupdict()
    if "n" in groups:
        limit = to_number(groups["n"])
        low, high = (limit, None) if groups["low"] else (None, limit)
    else:
        low, high = to_number(groups["min"]), to_number(groups["max"])
        if low > high or (groups["unit1"] and groups["unit1"] != groups["unit"]):
            return None
    return {
        "variable": capitalize(match["name"]),
        "min": low,
        "max": high,
        "unit": match["unit"],
    }


_READERS: dict[RequirementType, Callable[[str], dict | None]] = {
    RequirementType.SAMPLE_SIZE: _sample_size,
    RequirementType.REQUIRED_VARIABLES: _required_variables,
    RequirementType.GROUPS_CONDITIONS: _groups_conditions,
    RequirementType.MEASUREMENT_FREQUENCY: _measurement_frequency,
    RequirementType.EXPERIMENT_DURATION: _experiment_duration,
    RequirementType.MEASUREMENT_UNITS: _measurement_units,
    RequirementType.EXPECTED_RANGES: _expected_ranges,
}
