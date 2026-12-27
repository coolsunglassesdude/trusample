"""Patterns for the numbers, times and units that people write in a research plan."""

import re
from decimal import Decimal

_WORD_NUMBERS = {
    word: number
    for number, word in enumerate(
        "one two three four five six seven eight nine ten eleven twelve thirteen "
        "fourteen fifteen sixteen seventeen eighteen nineteen twenty".split(),
        start=1,
    )
}
_TENS = {
    word: number * 10
    for number, word in enumerate(
        "twenty thirty forty fifty sixty seventy eighty ninety".split(), start=2
    )
}
_UNITS_1_TO_9 = "one|two|three|four|five|six|seven|eight|nine"
NUMBER = (
    r"(?:\d{1,3}(?:,\d{3})+(?![\d.])|\d{1,9}(?:\.\d{1,6})?"
    rf"|(?:{'|'.join(_TENS)})[-\s](?:{_UNITS_1_TO_9})\b"
    rf"|(?:{'|'.join([*_TENS, *sorted(_WORD_NUMBERS, key=len, reverse=True)])})\b"
    r"|(?:one |a )hundred\b)"
)
DECIMAL = r"[-−–]?\d{1,9}(?:\.\d{1,6})?"
_TIME_UNITS = {
    "second": r"seconds?|secs?",
    "minute": r"minutes?|mins?",
    "hour": r"hours?|hrs?|h",
    "day": r"days?",
    "week": r"weeks?|wks?",
    "month": r"months?",
    "year": r"years?|yrs?",
}
TIME = "|".join(_TIME_UNITS.values())
LONG_TIME = "|".join(_TIME_UNITS[u] for u in ("day", "week", "month", "year"))
MEASURE_UNIT = (
    r"(?:°\s?[CF]|[µμmkcn]?[gmL](?:[²³]|\^[23])?(?:/[A-Za-z]{1,3}[²³]?)?|[µμmnk]?M|"
    r"[µμmk]?l|k?Pa|mmHg|bpm|ppm|ppb|lux|%|"
    r"(?:milli|centi|kilo)?met(?:re|er)s?|(?:milli|kilo)?grams?|(?:milli)?lit(?:re|er)s?|"
    r"percent|degrees Celsius)(?![\w/])"
)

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
UNIT = rf"(?:{_WORD_UNIT}|{_SYMBOL}(?:(?:\s?[/·]\s?|\s){_SYMBOL}){{0,3}})(?![\w/])"


def to_number(text: str) -> int | float:
    text = text.lower().replace("−", "-").replace("–", "-")
    if text.endswith("hundred"):
        return 100
    if text[0].isalpha():
        parts = re.split(r"[-\s]", text)
        return sum(_TENS.get(p) or _WORD_NUMBERS[p] for p in parts)
    number = Decimal(text.replace(",", ""))
    return int(number) if number == number.to_integral_value() else float(number)


def to_time_unit(text: str) -> str:
    return next(
        unit
        for unit, pattern in _TIME_UNITS.items()
        if re.fullmatch(pattern, text, re.IGNORECASE)
    )


def compile_pattern(pattern: str) -> re.Pattern:
    # A space in a pattern also matches a line break, and " ?" is an optional one.
    pattern = pattern.replace(" ?", r"\s*").replace(" ", r"\s+")
    return re.compile(pattern, re.IGNORECASE)


FREQUENCY = compile_pattern(
    rf"\bevery (?:(?P<n>{NUMBER}) |(?P<other>other |second ))?(?P<unit>{TIME})\b"
    r"|\bonce (?:a|per|every) (?P<once>hour|day|week|month|year)\b"
    r"|(?<!twice\s)(?<!times\s)\b(?P<adverb>hourly|daily|weekly|monthly|yearly|annually)\b"
)
_TOLERANCE = compile_pattern(rf"(?:±|\+/-) ?(?P<n>{NUMBER}) ?(?P<unit>{TIME})\b")
_ADVERBS = {
    "hourly": "hour",
    "daily": "day",
    "weekly": "week",
    "monthly": "month",
    "yearly": "year",
    "annually": "year",
}


def to_interval(sentence: str, match: re.Match) -> dict:
    """``match`` is where FREQUENCY was found in the sentence."""
    if match["adverb"]:
        interval = {"every": 1, "unit": _ADVERBS[match["adverb"].lower()]}
    elif match["once"]:
        interval = {"every": 1, "unit": match["once"].lower()}
    else:
        every = 2 if match["other"] else to_number(match["n"]) if match["n"] else 1
        interval = {"every": every, "unit": to_time_unit(match["unit"])}
    tolerance = _TOLERANCE.search(sentence, match.end())
    if tolerance and to_time_unit(tolerance["unit"]) == interval["unit"]:
        interval["tolerance"] = to_number(tolerance["n"])
    return interval
