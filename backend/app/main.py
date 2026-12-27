"""Application entry point: ``uvicorn app.main:create_app --factory``."""

import logging

from fastapi import FastAPI
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy.orm import sessionmaker

from app.api import (
    routes_brain,
    routes_datasets,
    routes_experiments,
    routes_files,
    routes_methodology,
    routes_projects,
    routes_research,
    routes_validation,
)
from app.api.body_limit import BodyLimitMiddleware
from app.api.errors import handle_brain_error, handle_validation_error
from app.config import Settings
from app.database.connection import create_db_engine
from app.explanation.client import ClaudeClient
from app.ingestion.storage import LocalOriginalStorage
from app.project_brain.errors import BrainError

logger = logging.getLogger(__name__)


def create_app(settings: Settings | None = None) -> FastAPI:
    # Uvicorn only sets up its own loggers; no effect if the host configured logging.
    logging.basicConfig(level=logging.INFO)
    settings = settings or Settings()
    if settings.auth_mode == "dev_header":
        logger.warning(
            "AUTH_MODE=dev_header trusts any X-User-Id header. Never deploy this."
        )

    app = FastAPI(title="TruSample API")
    app.state.settings = settings
    app.state.engine = create_db_engine(settings.database_url)
    app.state.session_factory = sessionmaker(app.state.engine, expire_on_commit=False)
    app.state.storage = LocalOriginalStorage(settings.storage_dir)
    app.state.claude = ClaudeClient(settings)

    app.add_middleware(BodyLimitMiddleware, max_bytes=settings.max_request_size_bytes)
    if settings.cors_origins:
        app.add_middleware(
            CORSMiddleware,
            allow_origins=settings.cors_origins,
            allow_methods=["*"],
            allow_headers=["*"],
        )

    app.add_exception_handler(BrainError, handle_brain_error)
    app.add_exception_handler(RequestValidationError, handle_validation_error)
    app.include_router(routes_projects.router)
    app.include_router(routes_files.router)
    app.include_router(routes_experiments.router)
    app.include_router(routes_methodology.router)
    app.include_router(routes_research.router)
    app.include_router(routes_brain.router)
    app.include_router(routes_datasets.router)
    app.include_router(routes_validation.router)
    return app
