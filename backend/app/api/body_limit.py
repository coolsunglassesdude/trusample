"""Stops oversized requests while they arrive, before they fill the disk."""

from fastapi import HTTPException
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from app.api.errors import error_response

# Anyone may send these, so nothing large is read into memory.
_AUTH_PREFIX, _AUTH_MAX_BYTES = "/api/v1/auth/", 20_000
_DETAIL = {"code": "request_too_large", "message": "The upload is too large."}


class BodyLimitMiddleware:
    def __init__(self, app: ASGIApp, max_bytes: int):
        self._app = app
        self._max_bytes = max_bytes

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self._app(scope, receive, send)
            return

        max_bytes = self._max_bytes
        if scope["path"].startswith(_AUTH_PREFIX):
            max_bytes = min(max_bytes, _AUTH_MAX_BYTES)
        declared = dict(scope["headers"]).get(b"content-length", b"")
        if declared.isdigit() and int(declared) > max_bytes:
            response = error_response(scope["path"], 413, _DETAIL)
            await response(scope, receive, send)
            return

        received = 0

        async def limited_receive() -> Message:
            # Also covers chunked requests, which declare no length.
            nonlocal received
            message = await receive()
            received += len(message.get("body", b""))
            if received > max_bytes:
                raise HTTPException(413, _DETAIL)
            return message

        await self._app(scope, limited_receive, send)
