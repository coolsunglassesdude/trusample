"""Turns errors into API responses.

The first endpoints answer with ``{"detail": ...}``. Those under ``/api/v1`` answer with
one code and one message; see ``app/api/v1/errors.py``.
"""

import json
import logging

from fastapi import Request, Response
from fastapi.exception_handlers import http_exception_handler
from fastapi.exceptions import RequestValidationError
from sqlalchemy.exc import OperationalError
from sqlalchemy.exc import TimeoutError as PoolTimeoutError
from starlette.exceptions import HTTPException

from app.accounts.errors import AccountError
from app.api.v1.errors import is_v1, v1_error, v1_validation_error
from app.database.busy import is_busy
from app.project_brain.errors import BrainError, ConflictError, NotFoundError
from app.usage import LimitError

logger = logging.getLogger(__name__)


async def handle_http_error(request: Request, error: HTTPException) -> Response:
    if is_v1(request.url.path):
        return v1_error(error.status_code, error.detail, error.headers)
    return await http_exception_handler(request, error)


def handle_brain_error(request: Request, error: BrainError) -> Response:
    if isinstance(error, (AccountError, LimitError)):
        status = error.status
    elif isinstance(error, NotFoundError):
        status = 404
    elif isinstance(error, ConflictError):
        status = 409
    else:
        status = 422
    detail = {"code": error.code, "message": error.message}
    return error_response(request.url.path, status, detail)


def handle_busy_database(
    request: Request, error: OperationalError | PoolTimeoutError
) -> Response:
    """Nothing was saved, and trying again usually works. Other errors stay unexpected."""
    if isinstance(error, OperationalError) and not is_busy(error):
        raise error
    logger.warning("Request refused, the database is busy error=%s", type(error).__name__)
    detail = {"code": "busy", "message": "TruSample is busy right now. Try again."}
    return error_response(request.url.path, 503, detail)


def handle_validation_error(request: Request, error: RequestValidationError) -> Response:
    """FastAPI's usual format, minus the submitted input.

    Echoing input would repeat research content, and crashes on malformed text.
    """
    if is_v1(request.url.path):
        return v1_validation_error(error)
    fields = ("type", "loc", "msg")
    detail = [{f: e[f] for f in fields} for e in error.errors()]
    return error_response(request.url.path, 422, detail)


def error_response(path: str, status: int, detail: object) -> Response:
    if is_v1(path):
        return v1_error(status, detail)
    # json.dumps escapes non-ASCII, so malformed Unicode cannot break it.
    return Response(json.dumps({"detail": detail}), status, media_type="application/json")
