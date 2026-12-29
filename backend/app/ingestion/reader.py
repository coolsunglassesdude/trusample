"""Reads one uploaded file, in a process of its own. Started by ``isolation.py``.

This process gets the open file and some limits, and nothing else: no settings, no keys
and no database address. It answers in JSON, so that the server never has to run or
unpickle anything that comes from here.
"""

import json
import os
import signal
import sys
import threading
from collections.abc import Callable
from dataclasses import asdict, replace
from typing import BinaryIO

from app.config import Settings
from app.dataset.profile import profile_table
from app.dataset.reading import locate_table, open_table
from app.dataset.rows import RowsWriter
from app.ingestion.errors import ParseError
from app.ingestion.isolation import REQUEST_VARIABLE
from app.ingestion.parsers import EXTRACTORS, PARSERS
from app.project_brain.errors import BrainError


def read_content(stream: BinaryIO, settings: Settings, *, file_type: str) -> dict:
    """What a file contains: a summary, and the passages of a document."""
    if extract := EXTRACTORS.get(file_type):
        document = extract(stream, settings)
        return {
            "summary": document.summary(),
            "passages": [asdict(passage) for passage in document.passages],
        }
    return {"summary": PARSERS[file_type](stream), "passages": []}


def read_table(
    stream: BinaryIO,
    settings: Settings,
    *,
    rows: BinaryIO,
    file_type: str,
    sheet_name: str | None,
    header_row: int | None,
) -> dict:
    """Describe a table, and copy its rows to ``rows``.

    Without a header row, find the file's only table first.
    """
    if header_row is None:
        sheet_name, header_row = locate_table(stream, file_type)
    with open_table(
        stream, file_type, sheet_name=sheet_name, header_row=header_row
    ) as table:
        writer = RowsWriter(rows, max_bytes=settings.max_prepared_dataset_bytes)
        inspection, profile = profile_table(
            replace(table, rows=writer.watch(table.rows)),
            max_cells=settings.max_dataset_cells,
        )
        writer.finish()
        return {
            "sheet_name": table.sheet_name,
            "header_row": header_row,
            "inspection": inspection.model_dump(mode="json"),
            "profile": profile.model_dump(mode="json"),
        }


TASKS: dict[str, Callable[..., dict]] = {"content": read_content, "table": read_table}


def answer(stream: BinaryIO, request: dict, rows: BinaryIO | None = None) -> dict:
    """The result, or the error in a form that can be sent to the server."""
    settings = Settings(_env_file=None, **request["limits"])
    options = request["options"] | ({"rows": rows} if rows else {})
    try:
        return {"result": TASKS[request["task"]](stream, settings, **options)}
    except BrainError as error:
        return {"error": "refused", "code": error.code, "message": error.message}
    except ParseError as error:
        return {"error": "unreadable", "code": error.code, "message": str(error)}
    except MemoryError:
        return {"error": "memory"}
    except Exception as error:  # malformed input can raise almost anything
        # Only its type: the message may quote the file.
        return {"error": "unexpected", "type": type(error).__name__}


def main() -> None:
    request = json.loads(os.environ[REQUEST_VARIABLE])
    _limit(request["seconds"], request["memory_bytes"])
    # Nothing that a library prints may end up in the answer or among the rows.
    output, rows = (os.fdopen(os.dup(number), "wb") for number in (1, 2))
    nowhere = os.open(os.devnull, os.O_WRONLY)
    for number in (1, 2):
        os.dup2(nowhere, number)
    with rows, open(0, "rb", closefd=False) as stream:
        data = json.dumps(
            answer(stream, request, rows if request["has_rows"] else None)
        ).encode()
    with output:
        output.write(data)


def _limit(seconds: float, memory_bytes: int) -> None:
    """Limits that hold even if the server is gone. While it runs, it is the one that
    stops this process in time.
    """
    timer = threading.Timer(seconds + 5, os._exit, [1])
    timer.daemon = True
    timer.start()
    if sys.platform != "win32":
        import resource

        resource.setrlimit(resource.RLIMIT_AS, (memory_bytes, memory_bytes))
        resource.setrlimit(resource.RLIMIT_CORE, (0, 0))  # a dump would hold the file
        # A server that is being stopped must find the job unfinished, not failed.
        signal.signal(signal.SIGTERM, signal.SIG_IGN)
