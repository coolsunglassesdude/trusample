"""Application entry point: ``uvicorn app.main:create_app --factory``."""

import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy.orm import sessionmaker
from starlette.concurrency import run_in_threadpool
from starlette.exceptions import HTTPException

from app.accounts import pages
from app.accounts.emails import register_account_jobs
from app.api import (
    routes_brain,
    routes_datasets,
    routes_experiments,
    routes_files,
    routes_methodology,
    routes_projects,
    routes_research,
    routes_validation,
    v1,
)
from app.api.body_limit import BodyLimitMiddleware
from app.api.errors import (
    handle_brain_error,
    handle_http_error,
    handle_validation_error,
)
from app.api.v1.errors import UnexpectedErrorMiddleware
from app.checks.service import register_run_jobs
from app.config import Settings
from app.database.connection import create_db_engine
from app.dataset.versions import register_dataset_jobs
from app.documents.service import register_document_jobs
from app.explanation.client import ClaudeClient
from app.explanation.findings import register_explanation_jobs
from app.ingestion.storage import LocalOriginalStorage
from app.jobs.queue import JobQueue
from app.jobs.worker import JobWorker
from app.project_brain.deletion import register_project_jobs
from app.project_brain.errors import BrainError
from app.reports.service import register_report_jobs

logger = logging.getLogger(__name__)


def create_app(settings: Settings | None = None) -> FastAPI:
    # Uvicorn only sets up its own loggers; no effect if the host configured logging.
    logging.basicConfig(level=logging.INFO)
    settings = settings or Settings()
    if settings.auth_mode == "dev_header":
        logger.warning(
            "AUTH_MODE=dev_header trusts any X-User-Id header. Never deploy this."
        )
    if settings.auth_mode == "accounts" and settings.api_url.startswith("http:"):
        logger.warning(
            "API_URL is on this computer, so sessions also work without https."
            " Never deploy this."
        )
    if settings.email_mode == "log":
        logger.warning("EMAIL_MODE=log writes emails to this log. Never deploy this.")

    app = FastAPI(title="TruSample API", lifespan=_run_background_jobs)
    app.state.settings = settings
    app.state.engine = create_db_engine(settings.database_url)
    app.state.session_factory = sessionmaker(app.state.engine, expire_on_commit=False)
    app.state.storage = LocalOriginalStorage(settings.storage_dir)
    app.state.claude = ClaudeClient(settings)
    app.state.jobs = JobQueue()
    register_project_jobs(app.state.jobs, app.state.storage)
    register_document_jobs(app.state.jobs, app.state.storage, settings)
    register_dataset_jobs(app.state.jobs, app.state.storage, settings)
    register_run_jobs(app.state.jobs, app.state.storage, settings)
    register_explanation_jobs(
        app.state.jobs, app.state.storage, settings, app.state.claude
    )
    register_report_jobs(app.state.jobs, app.state.storage)
    register_account_jobs(app.state.jobs, settings)

    # The last one added is the first to see a request.
    app.add_middleware(UnexpectedErrorMiddleware)
    app.add_middleware(BodyLimitMiddleware, max_bytes=settings.max_request_size_bytes)
    if settings.cors_origins:
        app.add_middleware(
            CORSMiddleware,
            allow_origins=settings.cors_origins,
            allow_methods=["*"],
            allow_headers=["*"],
            allow_credentials=settings.auth_mode == "accounts",  # the session cookie
            expose_headers=["Content-Disposition"],  # the name of a downloaded file
        )

    app.add_exception_handler(HTTPException, handle_http_error)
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
    app.include_router(v1.router)
    app.include_router(pages.router)
    return app


@asynccontextmanager
async def _run_background_jobs(app: FastAPI) -> AsyncIterator[None]:
    worker = JobWorker(
        app.state.session_factory,
        app.state.jobs,
        threads=app.state.settings.job_workers,
    )
    worker.start()
    try:
        yield
    finally:
        await run_in_threadpool(worker.stop)
