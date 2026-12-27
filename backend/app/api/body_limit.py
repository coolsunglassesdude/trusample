"""Stops oversized requests while they arrive, before they fill the disk."""

from fastapi import HTTPException
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from app.api.errors import error_response

_DETAIL = {"code": "request_too_large", "message": "The upload is too large."}


class BodyLimitMiddleware:
    def __init__(self, app: ASGIApp, max_bytes: int):
        self._app = app
        self._max_bytes = max_bytes

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self._app(scope, receive, send)
            return

        declared = dict(scope["headers"]).get(b"content-length", b"")
        if declared.isdigit() and int(declared) > self._max_bytes:
            response = error_response(scope["path"], 413, _DETAIL)
            await response(scope, receive, send)
            return

        received = 0

        async def limited_receive() -> Message:
            # Also covers chunked requests, which declare no length.
            nonlocal received
            message = await receive()
            received += len(message.get("body", b""))
            if received > self._max_bytes:
                raise HTTPException(413, _DETAIL)
            return message

        await self._app(scope, limited_receive, send)
