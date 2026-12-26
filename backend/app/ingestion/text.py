"""Text encoding detection shared by validation and parsing."""

import codecs
import re
from typing import BinaryIO

_CHUNK = 1024 * 1024
# Control characters that do not occur in real text files. Tab, newlines, form
# feed and Ctrl-Z (an old DOS end-of-file marker) are tolerated.
_BINARY_CHARS = re.compile(r"[\x00-\x08\x0e-\x19\x1b-\x1f]")


def detect_encoding(stream: BinaryIO) -> str | None:
    """Return the encoding that decodes the whole stream, or None if not text.

    cp1252 is tried last because Excel on Windows still writes it for CSV.
    """
    stream.seek(0)
    start = stream.read(4)
    if start.startswith((codecs.BOM_UTF16_LE, codecs.BOM_UTF16_BE)):
        candidates = ["utf-16"]
    else:
        candidates = ["utf-8-sig", "cp1252"]
    return next((c for c in candidates if _decodes(stream, c)), None)


def _decodes(stream: BinaryIO, encoding: str) -> bool:
    stream.seek(0)
    decoder = codecs.getincrementaldecoder(encoding)()
    try:
        while chunk := stream.read(_CHUNK):
            if _BINARY_CHARS.search(decoder.decode(chunk)):
                return False
        decoder.decode(b"", final=True)
    except UnicodeError:
        return False
    return True
