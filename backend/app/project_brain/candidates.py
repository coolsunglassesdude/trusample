"""Finds candidate methodology requirements in a document's extracted text.

Fixed rules look for common ways of writing a plan, such as "measured every 24
hours". They miss other wordings and can misread a sentence, so a candidate is only a
suggestion: a researcher must compare it with its quote and verify it.
"""

import re
from collections.abc import Iterable, Iterator, Sequence
from dataclasses import dataclass
from decimal import Decimal
from itertools import groupby

from app.database.models import DocumentPassage, RequirementKind
from app.project_brain.errors import InvalidError
from app.project_brain.requirements import check_value

MAX_QUOTE_CHARACTERS = 1000
_MAX_SECTION_CHARACTERS = 255


@dataclass(frozen=True)
class Candidate:
    kind: RequirementKind
    value: dict
    quote: str  # the sentence it was found in, with line breaks made spaces
    page: int | None
    section: str | None

    @property
    def key(self) -> tuple:
        return requirement_key(self.kind, self.value)


@dataclass(frozen=True)
class CandidateSearch:
    candidates: list[Candidate]
    # These describe other studies or outcomes, not the plan, so they were not read.
    skipped_sections: list[str]


def requirement_key(kind: RequirementKind, value: dict) -> tuple:
    """Equal for two requirements that say the same thing."""
    return kind, *(
        (name, item.casefold() if isinstance(item, str) and name != "unit" else item)
        for name, item in sorted(value.items())
        if item is not None
    )


def find_candidates(passages: Iterable[DocumentPassage]) -> CandidateSearch:
    found: dict[tuple, Candidate] = {}
    skipped: list[str] = []
    skipped_number: str | None = None  # "2" while inside section 2 and 2.1
    for section, group in groupby(passages, key=lambda p: p.section):
        number = _SECTION_NUMBER.match(section or "")
        is_subsection = bool(
            skipped_number and number and number[1].startswith(f"{skipped_number}.")
        )
        if is_subsection or _SKIPPED_SECTION.fullmatch(section or ""):
            if not is_subsection:
                skipped_number = number[1] if number else None
            if section not in skipped:
                skipped.append(section)
            continue
        skipped_number = None
        for candidate in _search_section(section, list(group)):
            found.setdefault(candidate.key, candidate)
    return CandidateSearch(list(found.values()), skipped)


def _search_section(
    section: str | None, passages: Sequence[DocumentPassage]
) -> Iterator[Candidate]:
    for start, sentence in _sentences(passages):
        if _OTHER_STUDIES.search(sentence):
            continue
        for kind, value, offset in _search_sentence(sentence):
            try:
                value = check_value(kind, value)
            except InvalidError:
                continue  # not a usable requirement, such as a count of 0
            yield Candidate(
                kind,
                value,
                " ".join(sentence.split()),
                _page_at(passages, start + offset),
                section[:_MAX_SECTION_CHARACTERS] if section else None,
            )


# Sentences


_SECTION_NUMBER = re.compile(r"(\d{1,2}(?:\.\d{1,2})*)\.?\s")
_SKIPPED_SECTION = re.compile(
    r"(?:\d{1,2}(?:\.\d{1,2})*\.?\s+)?(?:introduction|background|literature review|"
    r"related work|(?:results?|findings|discussion|conclusions?)"
    r"(?: and (?:discussion|conclusions?))?|limitations|references|bibliography|"
    r"acknowledge?ments?)\s*:?",
    re.IGNORECASE,
)
_OTHER_STUDIES = re.compile(
    r"\b(?:previous|prior|earlier|past|other) (?:stud(?:y|ies)|work|research|trials?)\b"
    r"|\bet al\.?,? (?:\(\d{4}\) )?(?:found|reported|showed|used|observed)",
    re.IGNORECASE,
)
_BOUNDARY = re.compile(
    r"(?<=[.!?])(?<!\be\.g\.)(?<!\bi\.e\.)(?<!\bca\.)(?<!\bapprox\.)(?<!\bFig\.)"
    r"(?<!\bvs\.)(?<!\bal\.)(?<!\bNo\.)(?<!\bno\.)\s+(?=[^\sa-z])"
    r"|\n\s*\n"
    r"|\n(?=\s*(?:[•▪‣*\uf0b7-]\s|\(?\d{1,2}[.)]\s|[A-Z][\w /-]{2,40}:\s))"
)


def _sentences(passages: Sequence[DocumentPassage]) -> Iterator[tuple[int, str]]:
    """Each sentence, with its position in the joined text of the passages."""
    text = "".join(passage.text for passage in passages)
    # Lines in PDFs and text files usually wrap; in Word each one is a paragraph.
    is_word = all(p.page is None and p.line is None for p in passages)
    boundary = re.compile(rf"\n|{_BOUNDARY.pattern}") if is_word else _BOUNDARY
    start = 0
    for end in [*(match.end() for match in boundary.finditer(text)), len(text)]:
        while end - start > MAX_QUOTE_CHARACTERS:  # such as a table without full stops
            cut = text.rfind(" ", start, start + MAX_QUOTE_CHARACTERS) + 1
            cut = cut if cut > start else start + MAX_QUOTE_CHARACTERS
            yield start, text[start:cut]
            start = cut
        if text[start:end].strip():
            yield start, text[start:end]
        start = end


def _page_at(passages: Sequence[DocumentPassage], position: int) -> int | None:
    for passage in passages:
        position -= len(passage.text)
        if position < 0:
            return passage.page
    return passages[-1].page


# Numbers, times and units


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
_NUMBER = (
    r"(?:\d{1,3}(?:,\d{3})+(?![\d.])|\d{1,9}(?:\.\d{1,6})?"
    rf"|(?:{'|'.join(_TENS)})[-\s](?:{_UNITS_1_TO_9})\b"
    rf"|(?:{'|'.join([*_TENS, *sorted(_WORD_NUMBERS, key=len, reverse=True)])})\b"
    r"|(?:one |a )hundred\b)"
)
_DECIMAL = r"[-−–]?\d{1,9}(?:\.\d{1,6})?"
_TIME_UNITS = {
    "second": r"seconds?|secs?",
    "minute": r"minutes?|mins?",
    "hour": r"hours?|hrs?|h",
    "day": r"days?",
    "week": r"weeks?|wks?",
    "month": r"months?",
    "year": r"years?|yrs?",
}
_TIME = "|".join(_TIME_UNITS.values())
_LONG_TIME = "|".join(_TIME_UNITS[u] for u in ("day", "week", "month", "year"))
_MEASURE_UNIT = (
    r"(?:°\s?[CF]|[µμmkcn]?[gmL](?:[²³]|\^[23])?(?:/[A-Za-z]{1,3}[²³]?)?|[µμmnk]?M|"
    r"[µμmk]?l|k?Pa|mmHg|bpm|ppm|ppb|lux|%|"
    r"(?:milli|centi|kilo)?met(?:re|er)s?|(?:milli|kilo)?grams?|(?:milli)?lit(?:re|er)s?|"
    r"percent|degrees Celsius)(?![\w/])"
)


def _number(text: str) -> int | float:
    text = text.lower().replace("−", "-").replace("–", "-")
    if text.endswith("hundred"):
        return 100
    if text[0].isalpha():
        parts = re.split(r"[-\s]", text)
        return sum(_TENS.get(p) or _WORD_NUMBERS[p] for p in parts)
    number = Decimal(text.replace(",", ""))
    return int(number) if number == number.to_integral_value() else float(number)


def _time_unit(text: str) -> str:
    return next(
        unit
        for unit, pattern in _TIME_UNITS.items()
        if re.fullmatch(pattern, text, re.IGNORECASE)
    )


def _compile(pattern: str) -> re.Pattern:
    # A space in a pattern also matches a line break, and " ?" is an optional one.
    pattern = pattern.replace(" ?", r"\s*").replace(" ", r"\s+")
    return re.compile(pattern, re.IGNORECASE)


Found = tuple[RequirementKind, dict, int]


def _search_sentence(sentence: str) -> Iterator[Found]:
    yield from _sample_sizes(sentence)
    yield from _groups(sentence)
    yield from _variables_and_intervals(sentence)
    yield from _durations(sentence)
    yield from _ranges(sentence)


# Sample size


_SUBJECT_NOUNS = (
    r"participants|patients|subjects|volunteers|students|children|adults|animals|mice|"
    r"rats|rabbits|plants|seedlings|samples|specimens|individuals|respondents|"
    r"interviewees|plots|people|women|men"
)
_STATED_SIZE = _compile(
    rf"\bsample size(?: of| is| was| will be|:| =)+ (?P<n>{_NUMBER})"
)
_CAPITAL_N = re.compile(rf"\bN\s*=\s*(?P<n>{_NUMBER})")
_GROUP_N = _compile(
    r"\b(?P<group>[a-z][\w-]*(?: [\w-]+)?) (?:groups?|plants|animals|patients) ?"
    rf"\(n ?= ?(?P<n>{_NUMBER})\)"
)
_COUNTED = _compile(
    rf"(?<![\w.,-])(?P<n>{_NUMBER}) (?:[a-z][\w-]* ){{0,4}}?(?:{_SUBJECT_NOUNS})\b"
)
_SAMPLE_CUE = _compile(
    r"\b(?:recruited|enrolled|included|selected|participated|took part|consist(?:s|ed) of|"
    r"compris(?:es|ed)|divided|randomi[sz]ed|randomly|grown|planted|used|collected from|"
    r"a total of|participants (?:were|will be))\b"
)
_NOT_THE_SAMPLE = _compile(
    r"\b(?:per|each|every|excluded|withdrew|dropped out|died|lost|of whom|remaining|"
    r"(?:assigned|allocated) to the [\w-]+ group)\b"
)


def _sample_sizes(sentence: str) -> Iterator[Found]:
    for match in _GROUP_N.finditer(sentence):
        group = _clean_name(match["group"])
        value = {"count": _number(match["n"]), "group": group}
        yield RequirementKind.SAMPLE_SIZE, value, match.start()
    stated = _STATED_SIZE.search(sentence) or _CAPITAL_N.search(sentence)
    if not stated and _SAMPLE_CUE.search(sentence):
        stated = _COUNTED.search(sentence)
    # "15 plants per group" is not the size of the whole experiment.
    if stated and not _NOT_THE_SAMPLE.search(_clause(sentence, stated)):
        value = {"count": _number(stated["n"])}
        yield RequirementKind.SAMPLE_SIZE, value, stated.start()


def _clause(sentence: str, match: re.Match) -> str:
    """The part of the sentence around a match, up to the nearest commas."""
    start = max(sentence.rfind(mark, 0, match.start()) for mark in ", ;".split()) + 1
    ends = [sentence.find(mark, match.end()) for mark in ", ;".split()]
    return sentence[start : min((e for e in ends if e >= 0), default=len(sentence))]


# Groups


_USUAL_GROUP = _compile(
    r"\b(?P<name>(?:negative |positive )?control|placebo|treatment|treated|untreated|"
    r"experimental|intervention) (?:groups?|condition)\b"
)
_GROUP_LIST = _compile(
    r"\b(?:groups|treatments|conditions) ?(?::|\(|were|are|will be|, namely) ?"
    r"(?P<names>[^.;:()]{3,200})"
)


def _groups(sentence: str) -> Iterator[Found]:
    for match in _GROUP_LIST.finditer(sentence):
        names = _split_list(match["names"])
        if len(names) > 1 and all(names):
            for name in names:
                name = re.sub(r"\s+groups?$", "", name)
                yield RequirementKind.GROUP, {"name": name}, match.start()
            return
    for match in _USUAL_GROUP.finditer(sentence):
        name = " ".join(match["name"].split())
        yield RequirementKind.GROUP, {"name": name}, match.start()


# Variables and how often they are measured


_BE = r"(?:was|were|is|are|will be|must be|should be)"
_VARIABLE_VERB = r"(?:measured|recorded|monitored|quantified|determined|assessed)"
_ANY_MEASURING = rf"(?:{_VARIABLE_VERB}|sampled|collected|taken|observed|weighed)"
_PASSIVE = _compile(
    rf"(?P<names>[^;:]{{2,200}}?) {_BE} (?:[a-z]+ly )?(?P<verb>{_ANY_MEASURING})\b"
)
_ACTIVE = _compile(
    rf"\bwe (?:will )?(?P<verb>measure|record|monitor|{_VARIABLE_VERB}) "
    r"(?P<names>[^.;:]{2,200}?)"
    r"(?= (?:every|once|hourly|daily|weekly|monthly|using|with|at|for|in|on|from|by)\b"
    r"|[.;]|\s*$)"
)
_MEASURED_IN = _compile(rf"\bmeasured in (?P<unit>{_MEASURE_UNIT})")
_NAME_WITH_UNIT = re.compile(rf"(?P<name>.+?)\s*\((?P<unit>{_MEASURE_UNIT})\)")
_FREQUENCY = _compile(
    rf"\bevery (?:(?P<n>{_NUMBER}) |(?P<other>other |second ))?(?P<unit>{_TIME})\b"
    r"|\bonce (?:a|per|every) (?P<once>hour|day|week|month|year)\b"
    r"|(?<!twice\s)(?<!times\s)\b(?P<adverb>hourly|daily|weekly|monthly|yearly|annually)\b"
)
_TOLERANCE = _compile(rf"(?:±|\+/-) ?(?P<n>{_NUMBER}) ?(?P<unit>{_TIME})\b")
_ADVERBS = {
    "hourly": "hour",
    "daily": "day",
    "weekly": "week",
    "monthly": "month",
    "yearly": "year",
    "annually": "year",
}
# Another action between the measurement and the frequency: "measured and watered daily".
_OTHER_ACTION = _compile(r"\b(?:and|then|but|while)\b.*\b[a-z]+(?:ed|en)\b")
_GENERIC_NAME = _compile(
    rf"(?:.* )?(?:measurements?|data|values?|readings?|observations?|variables?|they|it|"
    rf"these|this|that|which|who|we|{_SUBJECT_NOUNS})(?: .*)?"
)


def _variables_and_intervals(sentence: str) -> Iterator[Found]:
    measuring = _PASSIVE.search(sentence) or _ACTIVE.search(sentence)
    if measuring is None:
        return
    position = measuring.start("names")
    names = _variable_names(measuring["names"])
    measured_in = _MEASURED_IN.search(sentence)
    verb = measuring["verb"].lower()
    if not re.fullmatch("sampled|collected|taken|observed|weighed", verb):
        for name, unit in names:
            if unit is None and measured_in and len(names) == 1:
                unit = measured_in["unit"]
            yield RequirementKind.VARIABLE, {"name": name, "unit": unit}, position

    for frequency in _FREQUENCY.finditer(sentence, measuring.end("verb")):
        if _OTHER_ACTION.search(sentence, measuring.end("verb"), frequency.start()):
            return
        interval = _interval(sentence, frequency)
        # Without a clear name, the interval is proposed for every variable.
        for name in [name for name, _ in names] or [None]:
            value = {"variable": name, **interval}
            yield RequirementKind.MEASUREMENT_INTERVAL, value, frequency.start()
        return


def _interval(sentence: str, match: re.Match) -> dict:
    if match["adverb"]:
        interval = {"every": 1, "unit": _ADVERBS[match["adverb"].lower()]}
    elif match["once"]:
        interval = {"every": 1, "unit": match["once"].lower()}
    else:
        every = 2 if match["other"] else _number(match["n"]) if match["n"] else 1
        interval = {"every": every, "unit": _time_unit(match["unit"])}
    tolerance = _TOLERANCE.search(sentence, match.end())
    if tolerance and _time_unit(tolerance["unit"]) == interval["unit"]:
        interval["tolerance"] = _number(tolerance["n"])
    return interval


def _variable_names(text: str) -> list[tuple[str, str | None]]:
    """The variables in "Plant height (cm) and leaf area", or [] if unclear."""
    names = []
    for part in _split_list(text):
        with_unit = _NAME_WITH_UNIT.fullmatch(part)
        name = _clean_name(with_unit["name"] if with_unit else part)
        if not name or _GENERIC_NAME.fullmatch(name):
            return []
        names.append((name, with_unit["unit"] if with_unit else None))
    return names


def _split_list(text: str) -> list[str]:
    parts = re.split(r"\s*,\s*(?:and\s+|or\s+)?|\s+and\s+|\s+or\s+", text.strip())
    return [_clean_name(part) for part in parts]


def _clean_name(text: str) -> str:
    """A short name without its article, or "" if this is not simply a name."""
    text = " ".join(text.split()).strip(" ,•*")
    text = re.sub(
        r"^(?:the|a|an|each|both|all|either)\s+", "", text, flags=re.IGNORECASE
    )
    if len(text.split()) > 5 or not re.search(r"[^\W\d_]", text):
        return ""
    return text


# Duration


_STUDY = (
    r"(?:study|experiment|trial|intervention|treatment period|follow-up|"
    r"observation period)"
)
_LONG = rf"(?P<n>{_NUMBER})[-\s](?P<unit>{_LONG_TIME})\b"
_DURATIONS = (
    _compile(
        rf"\b{_STUDY}(?: period| duration)? (?:(?:was|is|will be) )?(?:[a-z]+ )?"
        rf"(?:lasts?|lasted|last|ran|run|runs|continued?|for|of|over)(?: for)?"
        rf"(?: a period of| a total of)? {_LONG}"
    ),
    _compile(
        rf"\b(?:study |experiment(?:al)? |trial )?duration ?(?::|is|was|will be|of) ?{_LONG}"
    ),
    _compile(
        r"\b(?:grown|followed(?: up)?|monitored|observed|cultivated) (?:for|over)"
        rf"(?: a period of| a total of)? {_LONG}"
    ),
    _compile(rf"(?<![\w.]){_LONG} {_STUDY}\b"),
)


def _durations(sentence: str) -> Iterator[Found]:
    for pattern in _DURATIONS:
        if match := pattern.search(sentence):
            value = {"amount": _number(match["n"]), "unit": _time_unit(match["unit"])}
            yield RequirementKind.DURATION, value, match.start()
            return


# Expected ranges. "Ranged from" describes a result, so it is not used.


_RULE = (
    r"(?:(?:was|were|is|are|will be) (?:kept|maintained|held)|"
    r"(?:must|should) (?:be|remain|stay)(?: kept| maintained)?)"
)
_RANGE_NAME = r"(?P<name>[a-z][^.,;:()]{1,60}?)"
_BETWEEN = _compile(
    rf"{_RANGE_NAME} {_RULE} (?:between|within|from|in the range of)"
    rf" (?P<min>{_DECIMAL}) ?(?P<unit1>{_MEASURE_UNIT})? ?(?:and|to|[-–−]) ?"
    rf"(?P<max>{_DECIMAL}) ?(?P<unit>{_MEASURE_UNIT})?"
)
_PLUS_MINUS = _compile(
    rf"{_RANGE_NAME} {_RULE} (?:at )?(?P<middle>{_DECIMAL}) ?(?P<unit1>{_MEASURE_UNIT})?"
    rf" ?(?:±|\+/-) ?(?P<margin>{_DECIMAL}) ?(?P<unit>{_MEASURE_UNIT})?"
)
_STATED_RANGE = _compile(
    r"\b(?:expected|acceptable|valid|permitted|allowed) range (?:for|of) "
    rf"(?:the )?{_RANGE_NAME} ?(?:is|was|:|=) ?(?:from |between )?"
    rf"(?P<min>{_DECIMAL}) ?(?P<unit1>{_MEASURE_UNIT})? ?(?:and|to|[-–−]) ?"
    rf"(?P<max>{_DECIMAL}) ?(?P<unit>{_MEASURE_UNIT})?"
)
_LIMIT = _compile(
    rf"{_RANGE_NAME} (?:must|should) (?:(?P<max>not exceed|be at most|be no more than|"
    rf"stay below)|(?P<min>be at least|not fall below)) (?P<n>{_DECIMAL}) ?"
    rf"(?P<unit>{_MEASURE_UNIT})?"
)


def _ranges(sentence: str) -> Iterator[Found]:
    for pattern in (_BETWEEN, _PLUS_MINUS, _STATED_RANGE, _LIMIT):
        for match in pattern.finditer(sentence):
            groups = match.groupdict()
            if "middle" in groups:
                middle, margin = (
                    Decimal(str(_number(groups[g]))) for g in ("middle", "margin")
                )
                bounds = {"min": float(middle - margin), "max": float(middle + margin)}
            elif "n" in groups:
                side = "max" if groups["max"] else "min"
                bounds = {side: _number(groups["n"])}
            else:
                bounds = {side: _number(groups[side]) for side in ("min", "max")}
            if name := _clean_name(groups["name"]):
                unit = groups["unit"] or groups.get("unit1")
                value = {"variable": name, **bounds, "unit": unit}
                yield RequirementKind.EXPECTED_RANGE, value, match.start()
