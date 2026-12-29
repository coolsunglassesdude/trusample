"""Reads uploaded files in a separate process, which is stopped if it takes too long.

A small file can be made so that reading it takes hours. A thread can't be stopped, and
would slow down everything else in the server meanwhile, but a process can.
"""

import json
import logging
import os
import subprocess
import sys
from pathlib import Path
from typing import BinaryIO

from app.config import Settings
from app.ingestion.errors import ParseError
from app.project_brain.errors import InvalidError

# Log codes and exception types only: anything else may reveal research information.
logger = logging.getLogger(__name__)

_BACKEND = Path(__file__).parents[2]
_START = (
    "import sys; sys.path.insert(0, sys.argv[1]);"
    " from app.ingestion.reader import main; main()"
)
# All that the process gets to see of the server's environment, which can hold keys.
# Without the first two, Windows can't start it or leaves files in the current folder.
_ENVIRONMENT = (
    "SYSTEMROOT",
    "SYSTEMDRIVE",
    "TEMP",
    "TMP",
    "TMPDIR",
    "LD_LIBRARY_PATH",
)
REQUEST_VARIABLE = "TRUSAMPLE_READ_REQUEST"
_LIMITS = (
    "max_document_pages",
    "max_document_characters",
    "max_dataset_cells",
    "max_prepared_dataset_bytes",
)


class FileReadError(Exception):
    """The file could not be read, for a reason that means nothing to a researcher."""


def read_apart(
    task: str,
    stream: BinaryIO,
    settings: Settings,
    *,
    seconds: float | None = None,
    rows: BinaryIO | None = None,
    **options,
) -> dict:
    """Do one of the ``TASKS`` in ``reader.py`` with a newly opened original.

    ``seconds`` is what is left of the time for this file, if it is read more than once.
    ``rows`` is a new real file, for the copy that the task "table" makes of the rows. Only
    use it if there was no error, and check it: it was written by the other process.
    Raises ParseError or InvalidError, which are safe to show, or FileReadError.
    """
    if seconds is None:
        seconds = settings.max_file_processing_seconds
    request = {
        "task": task,
        "options": options,
        "limits": {name: getattr(settings, name) for name in _LIMITS},
        "seconds": max(seconds, 0),
        "memory_bytes": settings.max_file_processing_memory_bytes,
        "has_rows": rows is not None,
    }
    try:
        answer = _run(stream, request, rows)
    except subprocess.TimeoutExpired:
        logger.warning("File reading stopped: too slow")
        raise ParseError(
            "This file could not be processed, because reading it took longer than "
            f"{settings.max_file_processing_seconds} seconds. Try a smaller or simpler "
            "version of it.",
            "processing_timeout",
        ) from None

    if "result" in answer:
        return answer["result"]
    match answer["error"]:
        case "refused":
            raise InvalidError(answer["code"], answer["message"])
        case "unreadable":
            raise ParseError(answer["message"], answer["code"])
        case "memory":
            raise ParseError(
                "This file could not be processed, because reading it needs too much "
                "memory. Try a smaller or simpler version of it.",
                "processing_memory",
            )
    logger.warning("File reading failed error=%s", answer.get("type"))
    raise FileReadError


def _run(stream: BinaryIO, request: dict, rows: BinaryIO | None) -> dict:
    """Start the process, and wait for its answer or for the end of its time."""
    environment = {k: v for k in _ENVIRONMENT if (v := os.environ.get(k))}
    # Not an argument, because every user of a computer can see those.
    environment[REQUEST_VARIABLE] = json.dumps(request)
    done = subprocess.run(
        # -I ignores the current folder, in which a planted module could be waiting.
        [sys.executable, "-I", "-c", _START, str(_BACKEND)],
        stdin=stream,  # the open file itself: the process never learns its path
        stdout=subprocess.PIPE,
        # Messages may quote the file, so they go nowhere: the process uses this for the
        # rows, because it is the only other file that Windows hands over so simply.
        stderr=rows or subprocess.DEVNULL,
        env=environment,
        timeout=request["seconds"],
        # Ctrl+C must stop the server only. Its unfinished jobs are then done later.
        start_new_session=True,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    )
    try:
        if done.returncode == 0:
            return json.loads(done.stdout)
    except ValueError:
        pass
    return {"error": "unexpected", "type": f"exit code {done.returncode}"}
