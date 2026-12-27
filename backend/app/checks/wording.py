"""How findings are worded. Every text is written by fixed rules."""

import re
from collections.abc import Iterable
from typing import Any

from app.dataset.names import to_words

_MAX_LISTED = 10
_MAX_SHOWN = 80
_IRREGULAR = {
    "larvae": "larva", "leaves": "leaf", "mice": "mouse", "people": "person",
    "children": "child", "women": "woman", "men": "man", "matrices": "matrix",
}  # fmt: skip
_UNCHANGED = {"biomass", "species", "series", "fish", "sheep"}


def describe_name(name: str) -> str:
    """ "Grain yield" for "grain_yield_t_ha". Names such as pH keep their capitals."""
    words = re.sub(r"(?:[^\w%]|_)+", " ", name).split()[: len(to_words(name))]
    if not words:
        return name
    first = words[0]
    if first == first.lower():
        words[0] = first[0].upper() + first[1:]
    return " ".join(words)


def in_text(label: str) -> str:
    """The label as it is written inside a sentence."""
    first = label.split(maxsplit=1)[0]
    if len(first) > 1 and first[1:] == first[1:].lower():
        return label[0].lower() + label[1:]
    return label


def count_of(number: int, noun: str) -> str:
    return f"{number:,} {noun if number == 1 else plural(noun)}"


def listing(items: Iterable[Any], limit: int = _MAX_LISTED) -> str:
    """Such as "1, 2 and 3", or "1, 2 and 40 more"."""
    texts = [shown(str(item)) for item in items]
    if len(texts) > limit:
        texts = [*texts[:limit], f"{len(texts) - limit:,} more"]
    if len(texts) < 2:
        return "".join(texts)
    return f"{', '.join(texts[:-1])} and {texts[-1]}"


def shown(text: str) -> str:
    """Short, and in quotation marks if spaces matter."""
    if text != " ".join(text.split()):
        text = f'"{text}"'
    return text if len(text) <= _MAX_SHOWN else f"{text[: _MAX_SHOWN - 1]}…"


def singular(word: str) -> str:
    """Of one word in lower case."""
    if word in _IRREGULAR:
        return _IRREGULAR[word]
    if word in _UNCHANGED or len(word) < 4 or not re.search("[^siu]s$", word):
        return word
    if word.endswith("ies"):
        return word[:-3] + "y"
    return word[:-2] if word.endswith(("ches", "shes", "sses", "xes")) else word[:-1]


def plural(noun: str) -> str:
    """Only the last word changes."""
    before, space, word = noun.rpartition(" ")
    many = next((m for m, one in _IRREGULAR.items() if one == word), None)
    if many is None:
        if word in _UNCHANGED:
            many = word
        elif re.search("[^aeiou]y$", word):
            many = word[:-1] + "ies"
        else:
            many = word + ("es" if word.endswith(("s", "x", "ch", "sh")) else "s")
    return before + space + many


def plain_number(value: float) -> str:
    return f"{value:.10g}"
