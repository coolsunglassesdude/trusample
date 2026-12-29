"""Environment-based configuration (prefix ``TRUSAMPLE_``)."""

from pathlib import Path
from typing import Literal, Self
from urllib.parse import urlsplit

from pydantic import Field, SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

MB = 1024 * 1024
_LOCAL = {"localhost", "127.0.0.1", "::1"}


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="TRUSAMPLE_",
        env_file=".env",
        extra="ignore",
        hide_input_in_errors=True,  # it can be a password, and errors are logged
    )

    # Unless this says "development", nothing meant for local development can be turned on,
    # whatever the addresses below are. So a server where it was forgotten is safe.
    environment: Literal["production", "development"] = "production"

    # Not shown, because it can hold a password.
    database_url: str = Field(default="sqlite:///./var/trusample.db", repr=False)
    # At most, for each server. Only with PostgreSQL, which limits them for all servers
    # together. Background jobs need some of them too.
    database_connections: int = Field(default=15, ge=5, le=100)
    storage_dir: Path = Path("./var/originals")

    # "accounts" is the real one. "dev_header" trusts any caller, and is for local
    # development only. "disabled" refuses everything.
    auth_mode: Literal["accounts", "dev_header", "disabled"] = "accounts"
    session_days: int = Field(default=14, ge=1, le=90)
    # Where people open the frontend, and where a browser reaches this API. Emails link to
    # both, and session cookies are Secure if the API's address starts with https.
    frontend_url: str = "http://localhost:3000"
    api_url: str = "http://localhost:8000"

    # Both are for local development and tests only.
    # The first endpoints, under /api/projects. The frontend only uses /api/v1.
    legacy_api_enabled: bool = False
    # /docs, /redoc and /openapi.json, which describe every endpoint to anyone.
    api_docs_enabled: bool = False

    # Without email, existing accounts work, but nobody can sign up or reset a password.
    # "log" writes the emails, with their links, to the server's log.
    email_mode: Literal["disabled", "log", "smtp"] = "disabled"
    email_from: str | None = None
    smtp_host: str | None = None
    smtp_port: int = Field(default=587, gt=0, le=65535)
    smtp_security: Literal["starttls", "tls", "none"] = "starttls"
    smtp_user: str | None = None
    smtp_password: SecretStr | None = None

    max_file_size_bytes: int = Field(default=50 * MB, gt=0)
    max_request_size_bytes: int = Field(default=200 * MB, gt=0)
    max_files_per_request: int = Field(default=20, gt=0)
    # .xlsx and .docx files are zip archives; this stops small files that expand
    # enormously.
    max_xlsx_uncompressed_bytes: int = Field(default=300 * MB, gt=0)

    # Limits how long reading and checking a dataset take.
    max_dataset_cells: int = Field(default=1_000_000, gt=0)
    # The rows of a dataset are copied once, in a form that can be read page by page. This
    # is the size of such a copy in memory: a small Excel file can hold one long text a
    # million times. On the disk it is compressed.
    max_prepared_dataset_bytes: int = Field(default=200 * MB, gt=0)
    # How many tables of rows one person may request at the same time, from each server.
    max_simultaneous_reads_per_user: int = Field(default=3, ge=1)

    # Larger documents are refused as a whole, never cut short.
    max_document_pages: int = Field(default=1000, gt=0)
    max_document_characters: int = Field(default=5_000_000, gt=0)

    # A new file is read in a process of its own, which is stopped at these limits. The one
    # for memory only works on Linux and similar systems, not on Windows.
    max_file_processing_seconds: int = Field(default=120, ge=1, le=3600)
    max_file_processing_memory_bytes: int = Field(default=1024 * MB, ge=256 * MB)

    # What one person may use, and everyone together. See app/usage.py. The last two limit
    # what Claude can cost.
    max_projects_per_user: int = Field(default=25, gt=0)
    max_storage_bytes_per_user: int = Field(default=1024 * MB, gt=0)
    max_storage_bytes: int = Field(default=50 * 1024 * MB, gt=0)
    max_uploads_per_hour: int = Field(default=60, gt=0)
    max_runs_and_reports_per_hour: int = Field(default=60, gt=0)
    max_explained_findings_per_day: int = Field(default=50, ge=0)
    max_explained_findings_per_day_in_total: int = Field(default=500, ge=0)

    # Without a key, explanations are off and nothing is ever sent to Claude.
    anthropic_api_key: SecretStr | None = None
    claude_model: str = "claude-opus-5-6"

    allowed_file_types: list[Literal["csv", "xlsx", "txt", "pdf", "docx"]] = [
        "csv",
        "xlsx",
        "txt",
        "pdf",
        "docx",
    ]
    cors_origins: list[str] = []

    # Background jobs that may run at the same time. Emails have workers of their own.
    job_workers: int = Field(default=2, ge=1, le=16)
    # New files that may be read at the same time, each by a process. One per person.
    file_workers: int = Field(default=2, ge=1, le=16)
    # Requests to Claude at the same time. One per person.
    explanation_workers: int = Field(default=2, ge=1, le=16)

    @field_validator("database_url")
    @classmethod
    def _check_database_url(cls, value: str) -> str:
        """Some hosts write postgres://, which SQLAlchemy doesn't know."""
        if value.startswith("postgres://"):
            return value.replace("postgres://", "postgresql://", 1)
        return value

    @field_validator("frontend_url", "api_url")
    @classmethod
    def _check_url(cls, value: str) -> str:
        url = urlsplit(value)
        if url.scheme not in ("http", "https") or not url.hostname:
            raise ValueError("must be a full address, such as https://example.org")
        if url.query or url.fragment:
            raise ValueError("must not have anything after ? or #")
        if url.scheme == "http" and not _is_local(value):
            raise ValueError("must start with https, except on this computer")
        return value.rstrip("/")

    @field_validator("cors_origins")
    @classmethod
    def _check_origins(cls, values: list[str]) -> list[str]:
        for value in values:
            if value == "*":  # see _check_accounts
                continue
            url = urlsplit(value)
            if (
                url.scheme not in ("http", "https")
                or not url.hostname
                or value != f"{url.scheme}://{url.netloc}"
            ):
                raise ValueError(
                    "each must be like https://example.org, with nothing after it"
                )
            if url.scheme == "http" and not _is_local(value):
                raise ValueError("each must start with https, except on this computer")
        return values

    @model_validator(mode="after")
    def _check_environment(self) -> Self:
        """Nothing meant for local development is on in production, even on localhost."""
        if self.environment == "development":
            return self
        for is_on, option in (
            (self.auth_mode == "dev_header", "auth_mode=dev_header"),
            (self.email_mode == "log", "email_mode=log"),
            (self.legacy_api_enabled, "legacy_api_enabled=true"),
            (self.api_docs_enabled, "api_docs_enabled=true"),
        ):
            if is_on:
                raise ValueError(
                    f"{option} is for local development only, and needs"
                    " TRUSAMPLE_ENVIRONMENT=development"
                )
        return self

    @model_validator(mode="after")
    def _check_public(self) -> Self:
        """Once any address is public, development options are refused there too."""
        addresses = [self.frontend_url, self.api_url, *self.cors_origins]
        if all(url == "*" or _is_local(url) for url in addresses):
            return self
        if self.auth_mode == "dev_header":
            raise ValueError(
                "auth_mode=dev_header trusts every caller, so all addresses must be on"
                " this computer"
            )
        if self.email_mode == "log":
            raise ValueError(
                "email_mode=log shows links to anyone who can read the log, so all"
                " addresses must be on this computer"
            )
        if self.legacy_api_enabled:
            raise ValueError(
                "legacy_api_enabled=true turns on endpoints for local development, so"
                " all addresses must be on this computer"
            )
        if self.api_docs_enabled:
            raise ValueError(
                "api_docs_enabled=true describes the API to anyone, so all addresses"
                " must be on this computer"
            )
        if _is_local(self.api_url):
            raise ValueError(
                "api_url must be this API's own https address, because the others are"
                " not on this computer"
            )
        return self

    @model_validator(mode="after")
    def _check_accounts(self) -> Self:
        if self.auth_mode == "accounts" and "*" in self.cors_origins:
            raise ValueError(
                "cors_origins can't be * because browsers send the session"
            )
        if self.email_mode == "smtp":
            if not (self.smtp_host and self.email_from):
                raise ValueError("email_mode=smtp needs smtp_host and email_from")
            if bool(self.smtp_user) != bool(self.smtp_password):
                raise ValueError("smtp_user and smtp_password belong together")
            if self.smtp_security == "none" and self.smtp_host not in _LOCAL:
                raise ValueError("smtp_security=none is only allowed on this computer")
        return self


def _is_local(url: str) -> bool:
    return urlsplit(url).hostname in _LOCAL
