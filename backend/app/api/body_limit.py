"""Stops oversized requests while they arrive, before they fill the memory or the disk.

A request is read before its route checks who is asking. So this checks it first for
anything that is not small.
"""

from fastapi import HTTPException, Request
from fastapi.concurrency import run_in_threadpool
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from app.api.dependencies import get_current_user_id
from app.api.errors import error_response
from app.project_brain.errors import BrainError

# Anyone may send this much.
_SMALL_BYTES = 20_000
# Reading JSON stops all other requests for a moment, so only uploads may be larger.
_JSON_BYTES = 1_000_000
_AUTH_PREFIX = "/api/v1/auth/"
_DETAIL = {"code": "request_too_large", "message": "The upload is too large."}


class BodyLimitMiddleware:
    def __init__(self, app: ASGIApp, max_bytes: int):
        self._app = app
        self._max_bytes = max_bytes

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self._app(scope, receive, send)
            return

        headers = dict(scope["headers"])
        max_bytes = self._max_bytes_of(scope["path"], headers.get(b"content-type", b""))
        is_checked = False

        async def check(size: int) -> None:
            nonlocal is_checked
            if size > _SMALL_BYTES and max_bytes > _SMALL_BYTES and not is_checked:
                await run_in_threadpool(_require_user, Request(scope))
                is_checked = True
            if size > max_bytes:
                raise HTTPException(413, _DETAIL)

        declared = headers.get(b"content-length", b"")
        if declared.isdigit():
            try:
                await check(int(declared))
            except HTTPException as error:
                response = error_response(
                    scope["path"], error.status_code, error.detail
                )
                await response(scope, receive, send)
                return

        received = 0

        async def limited_receive() -> Message:
            # Also covers chunked requests, which declare no length.
            nonlocal received
            message = await receive()
            received += len(message.get("body", b""))
            await check(received)
            return message

        await self._app(scope, limited_receive, send)

    def _max_bytes_of(self, path: str, content_type: bytes) -> int:
        if path.startswith(_AUTH_PREFIX):
            return min(self._max_bytes, _SMALL_BYTES)
        if content_type.lower().startswith(b"multipart/form-data"):
            return self._max_bytes
        return min(self._max_bytes, _JSON_BYTES)


def _require_user(request: Request) -> None:
    try:
        get_current_user_id(
            request, request.app.state.settings, request.headers.get("x-user-id")
        )
    except BrainError as error:  # another website; see check_origin
        detail = {"code": error.code, "message": error.message}
        raise HTTPException(getattr(error, "status", 403), detail) from None
