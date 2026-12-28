"""Text encoding detection shared by validation and parsing."""

import codecs
import io
import re
from typing import BinaryIO

from app.ingestion.errors import ParseError

_CHUNK = 1024 * 1024
# Control characters that do not occur in real text files. Tab, newlines, form
# feed and Ctrl-Z (an old DOS end-of-file marker) are tolerated.
_BINARY_CHARS = re.compile(r"[\x00-\x08\x0e-\x19\x1b-\x1f]")


class _TextReader(io.TextIOWrapper):
    """Leaves the stream open, because whoever opened it may read it again."""

    def close(self) -> None:
        try:
            self.detach()
        except ValueError:  # already done
            pass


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


def open_text(stream: BinaryIO) -> tuple[io.TextIOWrapper, str]:
    """Return a reader that keeps the original line endings, and the encoding."""
    encoding = detect_encoding(stream)
    if encoding is None:
        raise ParseError("The text encoding could not be recognised.")
    stream.seek(0)
    return _TextReader(stream, encoding=encoding, newline=""), encoding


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
