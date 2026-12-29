"""The prepared copy of a table: its rows in small blocks, so a page needs few of them.

The process that reads an original writes it, see ``app/ingestion/reader.py``. After that
the server needs no original any more. Values keep their type. A long text is kept in full
for the checks, but apart from its row, so that showing the row doesn't need it.

A file is: the blocks, the index, and the length of the index with ``_END``. Blocks and
index are compressed JSON, so reading them can't run or unpickle anything.
"""

import datetime as dt
import json
import zlib
from bisect import bisect_right
from collections.abc import Collection, Iterator, Sequence
from itertools import accumulate
from typing import Any, BinaryIO

from app.dataset.display import MAX_TEXT_LENGTH, as_text
from app.dataset.reading import FORMULA_WITHOUT_RESULT, is_blank
from app.project_brain.errors import InvalidError

NumberedRow = tuple[int, Sequence[Any]]

_BLOCK_ROWS = 200
# A block also ends once it is this large, but it always holds at least one row.
_BLOCK_BYTES = 1024 * 1024
# More than such a block can need, because a row has up to 1,000 values of limited length.
# It is also more than the index of the largest table.
_MAX_BLOCK_BYTES = 16 * _BLOCK_BYTES
_END = b"TRUROWS1"
_LENGTH_BYTES = 8


class DamagedRowsError(Exception):
    """This is not a complete prepared copy."""


class RowsWriter:
    """Writes the rows with a value while another function reads them."""

    def __init__(self, target: BinaryIO, *, max_bytes: int):
        self._target = target
        self._max_bytes = max_bytes
        self._index: list[list[int]] = []
        self._offset = 0
        self._total = 0
        self._start_block()

    def watch(self, rows: Iterator[NumberedRow]) -> Iterator[NumberedRow]:
        for number, row in rows:
            yield number, row  # the reader stops here if the table is too large
            # Blank cells at the end are the same as none.
            filled = [n for n, value in enumerate(row, 1) if not is_blank(value)]
            if filled:
                self._add(number, row[: filled[-1]])

    def finish(self) -> None:
        self._end_block()
        index = zlib.compress(json.dumps(self._index).encode())
        self._target.write(index)
        self._target.write(len(index).to_bytes(_LENGTH_BYTES, "big") + _END)
        self._target.flush()

    def _add(self, number: int, row: Sequence[Any]) -> None:
        values = [self._pack(value) for value in row]
        text = json.dumps([number, values], separators=(",", ":"))
        self._rows.append(text)
        self._grow(len(text) + 1)
        if len(self._rows) == _BLOCK_ROWS or self._size >= _BLOCK_BYTES:
            self._end_block()

    def _pack(self, value: Any) -> Any:
        """What JSON has no type for becomes a list."""
        if isinstance(value, str) and len(value) > MAX_TEXT_LENGTH:
            if value not in self._long:  # Excel files often repeat a text
                self._long[value] = len(self._long)
                self._grow(len(json.dumps(value)) + 1)
            start = None if is_blank(value) else value[:MAX_TEXT_LENGTH]
            return ["long", self._long[value], start]
        if value is None or isinstance(value, (str, int, float)):  # bool is an int
            return value
        if value is FORMULA_WITHOUT_RESULT:
            return ["formula"]
        if isinstance(value, dt.datetime):  # before date, which it also is
            return ["datetime", value.isoformat()]
        if isinstance(value, dt.date):
            return ["date", value.isoformat()]
        if isinstance(value, dt.time):
            return ["time", value.isoformat()]
        if isinstance(value, dt.timedelta):
            return ["duration", value.days, value.seconds, value.microseconds]
        raise TypeError(type(value).__name__)

    def _grow(self, size: int) -> None:
        """A small file can hold one long text a million times."""
        self._size += size
        self._total += size
        if self._total > self._max_bytes:
            raise InvalidError(
                "dataset_too_large",
                "The table holds too much text. Split it into smaller files.",
            )

    def _start_block(self) -> None:
        self._rows: list[str] = []
        self._long: dict[str, int] = {}
        self._size = 0
        self._total += 4  # the brackets around both lists

    def _end_block(self) -> None:
        if not self._rows:
            return
        first = json.loads(self._rows[0])[0]
        rows = f"[{','.join(self._rows)}]".encode()
        long = b""
        if self._long:
            long = json.dumps(list(self._long), separators=(",", ":")).encode()
        entry = [first, len(self._rows), self._offset]
        for data in (rows, long):
            packed = zlib.compress(data) if data else b""
            self._target.write(packed)
            self._offset += len(packed)
            entry += [len(packed), len(data)]
        self._index.append(entry)
        self._start_block()


class PreparedRows:
    """Reads a prepared copy. Raises DamagedRowsError if that is not what it is."""

    def __init__(self, stream: BinaryIO):
        self._stream = stream
        size = stream.seek(0, 2)
        ending = self._read(size - _LENGTH_BYTES - len(_END), _LENGTH_BYTES + len(_END))
        length = int.from_bytes(ending[:_LENGTH_BYTES], "big")
        start = size - len(ending) - length
        if not ending.endswith(_END) or length > _MAX_BLOCK_BYTES or start < 0:
            raise DamagedRowsError
        self._blocks = _load(self._read(start, length), _MAX_BLOCK_BYTES)
        try:
            self._check_blocks(start)
        except (TypeError, ValueError):
            raise DamagedRowsError from None
        # How many rows there are up to the end of each block.
        self._ends = list(accumulate(block[1] for block in self._blocks))

    def _check_blocks(self, end: int) -> None:
        """The blocks follow one another, and fill the file."""
        expected = 0
        for _, count, offset, length, size, long_length, long_size in self._blocks:
            if (
                offset != expected
                or min(count, length, size) < 1
                or min(long_length, long_size) < 0
                or bool(long_length) != bool(long_size)
                or size > _MAX_BLOCK_BYTES
            ):
                raise DamagedRowsError
            expected += length + long_length
        if expected != end:
            raise DamagedRowsError

    @property
    def row_count(self) -> int:
        return self._ends[-1] if self._ends else 0

    @property
    def size_in_memory(self) -> int:
        """About how much there is to read, which can be far more than the file's size."""
        return sum(block[4] + block[6] for block in self._blocks)

    def all(self) -> Iterator[NumberedRow]:
        """Every row with its number in the file, and each value as the original has it."""
        for block in self._blocks:
            long = self._load_block(block[2] + block[3], block[5], block[6])
            for number, row in self._rows_of(block):
                yield number, [_unpack(value, long) for value in row]

    def shown(self, start: int, count: int, width: int) -> list[tuple[int, list]]:
        """Some rows as text, see ``_shown``. The first row is 0."""
        found = []
        position = bisect_right(self._ends, start)
        while len(found) < count and position < len(self._blocks):
            block = self._blocks[position]
            skipped = max(start - (self._ends[position] - block[1]), 0)
            wanted = self._rows_of(block)[skipped : skipped + count - len(found)]
            found += [(number, _shown_row(row, width)) for number, row in wanted]
            position += 1
        return found

    def shown_numbers(
        self, numbers: Collection[int], width: int
    ) -> list[tuple[int, list]]:
        """The same for rows with these numbers in the file, in file order."""
        firsts = [block[0] for block in self._blocks]
        found = []
        wanted = set(numbers)
        for position in sorted({bisect_right(firsts, n) - 1 for n in wanted} - {-1}):
            found += [
                (number, _shown_row(row, width))
                for number, row in self._rows_of(self._blocks[position])
                if number in wanted
            ]
        return found

    def _rows_of(self, block: list[int]) -> list:
        rows = self._load_block(block[2], block[3], block[4])
        if len(rows) != block[1]:
            raise DamagedRowsError
        return rows

    def _load_block(self, offset: int, length: int, size: int) -> list:
        return _load(self._read(offset, length), size) if length else []

    def _read(self, offset: int, length: int) -> bytes:
        if offset < 0:
            raise DamagedRowsError
        self._stream.seek(offset)
        data = self._stream.read(length)
        if len(data) != length:
            raise DamagedRowsError
        return data


def _load(data: bytes, max_size: int) -> list:
    """Never takes more memory than announced, whatever the data claims to be."""
    unpacker = zlib.decompressobj()
    try:
        text = unpacker.decompress(data, max_size)
        # At the exact size, it may not have noticed the end yet.
        if not unpacker.eof and (
            unpacker.decompress(unpacker.unconsumed_tail, 1) or not unpacker.eof
        ):
            raise DamagedRowsError
        found = json.loads(text)
    except (zlib.error, ValueError):
        raise DamagedRowsError from None
    if not isinstance(found, list):
        raise DamagedRowsError
    return found


def _unpack(value: Any, long: Sequence[str]) -> Any:
    if not isinstance(value, list):
        return value
    kind, *parts = value
    match kind:
        case "long":
            return long[parts[0]]
        case "formula":
            return FORMULA_WITHOUT_RESULT
        case "datetime":
            return dt.datetime.fromisoformat(parts[0])
        case "date":
            return dt.date.fromisoformat(parts[0])
        case "time":
            return dt.time.fromisoformat(parts[0])
        case "duration":
            return dt.timedelta(*parts)
    raise DamagedRowsError


def _shown(value: Any) -> str | None:
    """As written, but no longer than a table can show. Only blank ones are None."""
    if isinstance(value, list) and value[0] == "long":
        start = value[2]
        return None if start is None else f"{start}…"
    return as_text(_unpack(value, ()))


def _shown_row(row: Sequence[Any], width: int) -> list[str | None]:
    values = [_shown(value) for value in row[:width]]
    return values + [None] * (width - len(values))
