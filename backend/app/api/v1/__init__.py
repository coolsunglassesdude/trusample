"""The API that the frontend uses. Its names, values and errors are the frontend's own.

Add a ``routes_`` module per feature, and base its bodies on
``app.api.v1.schemas.Schema``.
"""

from fastapi import APIRouter

from app.api.v1 import (
    routes_auth,
    routes_consent,
    routes_datasets,
    routes_documents,
    routes_explanations,
    routes_projects,
    routes_reports,
    routes_validation,
    routes_workspace,
)
from app.api.v1.errors import PREFIX

router = APIRouter(prefix=PREFIX)
router.include_router(routes_auth.router)
router.include_router(routes_consent.router)
router.include_router(routes_projects.router)
router.include_router(routes_documents.router)
router.include_router(routes_datasets.router)
router.include_router(routes_validation.router)
router.include_router(routes_explanations.router)
router.include_router(routes_reports.router)
router.include_router(routes_workspace.router)
