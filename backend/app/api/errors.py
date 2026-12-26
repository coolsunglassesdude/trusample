"""Maps Project Brain errors onto the API's ``{code, message}`` convention."""

from fastapi import Request
from fastapi.responses import JSONResponse

from app.project_brain.errors import BrainError, ConflictError, NotFoundError


def handle_brain_error(_request: Request, error: BrainError) -> JSONResponse:
    if isinstance(error, NotFoundError):
        status = 404
    elif isinstance(error, ConflictError):
        status = 409
    else:
        status = 422
    return JSONResponse(
        {"detail": {"code": error.code, "message": error.message}}, status
    )
