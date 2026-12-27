"""Environment-based configuration (prefix ``TRUSAMPLE_``)."""

from pathlib import Path
from typing import Literal

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

MB = 1024 * 1024


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="TRUSAMPLE_", env_file=".env", extra="ignore"
    )

    database_url: str = "sqlite:///./var/trusample.db"
    storage_dir: Path = Path("./var/originals")

    # Fails closed: nothing is accessible until auth is deliberately configured.
    auth_mode: Literal["disabled", "dev_header"] = "disabled"

    max_file_size_bytes: int = Field(default=50 * MB, gt=0)
    max_request_size_bytes: int = Field(default=200 * MB, gt=0)
    max_files_per_request: int = Field(default=20, gt=0)
    # .xlsx and .docx files are zip archives; this stops small files that expand
    # enormously.
    max_xlsx_uncompressed_bytes: int = Field(default=300 * MB, gt=0)

    # A dataset is read again for every page of rows, and under /api/projects it is also
    # inspected during the request. This limits how long both take.
    max_dataset_cells: int = Field(default=1_000_000, gt=0)

    # Document text is extracted during the upload. Larger documents are refused as a
    # whole, never cut short.
    max_document_pages: int = Field(default=1000, gt=0)
    max_document_characters: int = Field(default=5_000_000, gt=0)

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

    # Background jobs that may run at the same time.
    job_workers: int = Field(default=2, ge=1, le=16)
