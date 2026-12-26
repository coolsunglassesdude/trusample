"""Turns errors into API responses."""

import json

from fastapi import Request, Response
from fastapi.exceptions import RequestValidationError

from app.project_brain.errors import BrainError, ConflictError, NotFoundError


def handle_brain_error(_request: Request, error: BrainError) -> Response:
    if isinstance(error, NotFoundError):
        status = 404
    elif isinstance(error, ConflictError):
        status = 409
    else:
        status = 422
    return _error_response({"code": error.code, "message": error.message}, status)


def handle_validation_error(
    _request: Request, error: RequestValidationError
) -> Response:
    """FastAPI's usual format, minus the submitted input.

    Echoing input would repeat research content, and crashes on malformed text.
    """
    fields = ("type", "loc", "msg")
    return _error_response([{f: e[f] for f in fields} for e in error.errors()], 422)


def _error_response(detail: object, status: int) -> Response:
    # json.dumps escapes non-ASCII, so malformed Unicode cannot break it.
    return Response(json.dumps({"detail": detail}), status, media_type="application/json")
