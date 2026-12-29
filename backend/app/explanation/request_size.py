"""Keeps every request to Claude short enough.

What must be sent goes first. Anything else is only added while there is space, and is
sent whole or not at all.
"""

import json
from typing import Any

# The instructions and the content together. ``client.py`` sends nothing that is longer.
MAX_REQUEST_CHARACTERS = 60_000


def to_json(value: Any) -> str:
    """As it is sent, so that the characters are counted correctly."""
    return json.dumps(value, ensure_ascii=False)


class Space:
    """What is left of one request."""

    def __init__(self, instructions: str, content: dict):
        """``content`` is what is always sent, with empty lists for the rest."""
        self._left = MAX_REQUEST_CHARACTERS - len(instructions) - len(to_json(content))

    def take(self, item: dict, *, mentions: int = 0) -> bool:
        """Whether it still fits. ``mentions`` counts the lists that name its ID."""
        size = len(to_json(item)) + 2  # with ", " after it
        size += mentions * (len(to_json(item["id"])) + 2)
        if size > self._left:
            return False
        self._left -= size
        return True
