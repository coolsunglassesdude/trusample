"""The one error format of ``/api/v1``: ``{"code": ..., "message": ...}``.

The codes are those of the frontend's ``ServiceError``. The message is a sentence that
the frontend shows to the researcher as it is.
"""

import json
import logging
import traceback
from collections.abc import Mapping
from typing import Literal

from fastapi import Response
from fastapi.exceptions import RequestValidationError
from starlette.types import ASGIApp, Message, Receive, Scope, Send

logger = logging.getLogger(__name__)

PREFIX = "/api/v1"

ErrorCode = Literal[
    "not_found", "unauthenticated", "forbidden", "invalid", "unavailable", "unknown"
]
_CODES: dict[int, ErrorCode] = {
    400: "invalid",
    401: "unauthenticated",
    403: "forbidden",
    404: "not_found",
    409: "invalid",
    413: "invalid",
    415: "invalid",
    422: "invalid",
    # The frontend offers "Try again" for these.
    429: "unavailable",
    502: "unavailable",
    503: "unavailable",
    504: "unavailable",
}
# Used when the error has no message of its own.
_MESSAGES: dict[ErrorCode, str] = {
    "not_found": "This does not exist.",
    "unauthenticated": "Sign-in is required.",
    "forbidden": "You do not have access to this.",
    "invalid": "The request is not valid.",
    "unavailable": "The service did not respond. Try again.",
    "unknown": "Something went wrong. Try again.",
}


def is_v1(path: str) -> bool:
    return path == PREFIX or path.startswith(f"{PREFIX}/")


def v1_error(
    status: int, detail: object = None, headers: Mapping[str, str] | None = None
) -> Response:
    """``detail`` is what the rest of the backend uses: a code and a message."""
    code = _CODES.get(status, "unknown")
    message = detail.get("message") if isinstance(detail, dict) else None
    # json.dumps escapes non-ASCII, so malformed Unicode cannot break it.
    body = json.dumps({"code": code, "message": message or _MESSAGES[code]})
    return Response(body, status, headers, media_type="application/json")


def v1_validation_error(error: RequestValidationError) -> Response:
    """Describe the first problem, without repeating what was submitted."""
    first = error.errors()[0]
    place, *fields = first["loc"]
    if place == "path":
        # Nothing can have an ID of the wrong form.
        name = str(fields[0]).removesuffix("_id").replace("version", "dataset version")
        return v1_error(404, {"message": f"This {name} does not exist."})
    if first["type"] == "json_invalid" or not fields:
        return v1_error(422)
    if first["type"] == "value_error":  # written by us, as a whole sentence
        message = first["msg"].removeprefix("Value error, ")
        return v1_error(422, {"message": message})
    field = ".".join(str(part) for part in fields)
    return v1_error(422, {"message": f"{field}: {first['msg']}"})


class UnexpectedErrorMiddleware:
    """Gives unexpected errors under ``/api/v1`` the same format.

    An exception handler would run outside the CORS headers, so a browser could not
    read the answer. Other paths are left alone.
    """

    def __init__(self, app: ASGIApp):
        self._app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http" or not is_v1(scope["path"]):
            await self._app(scope, receive, send)
            return

        started = False

        async def watched_send(message: Message) -> None:
            nonlocal started
            started = started or message["type"] == "http.response.start"
            await send(message)

        try:
            await self._app(scope, receive, watched_send)
        except Exception as error:
            if started:
                raise  # too late to answer differently
            # Where it happened, but not the message, which may hold research content.
            logger.error(
                "Request failed error=%s\n%s",
                type(error).__name__,
                "".join(traceback.format_tb(error.__traceback__)),
            )
            await v1_error(500)(scope, receive, send)
