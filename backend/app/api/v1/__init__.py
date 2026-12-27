"""The API that the frontend uses. Its names, values and errors are the frontend's own.

Add endpoints to ``router``, and base their bodies on ``app.api.v1.schemas.Schema``.
"""

from fastapi import APIRouter

from app.api.v1.errors import PREFIX

router = APIRouter(prefix=PREFIX)
