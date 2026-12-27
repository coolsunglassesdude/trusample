"""The contract between file sources and the common ingestion pipeline."""

from dataclasses import dataclass
from typing import BinaryIO

from app.database.models import SourceType


@dataclass
class IncomingFile:
    """A file received from any source.

    Every integration's only job is to produce these. ``stream`` must be a
    seekable binary stream (e.g. a ``SpooledTemporaryFile`` for cloud downloads).
    """

    filename: str
    stream: BinaryIO
    source_type: SourceType
    content_type: str | None = None
    source_path: str | None = None
    source_file_id: str | None = None

    @property
    def lineage_key(self) -> str:
        """Identifies "the same file" across uploads, for version numbering."""
        if self.source_file_id:
            return f"{self.source_type.value}:{self.source_file_id}"
        return f"local:{self.source_path or self.filename}"
