"""Rebuild document passages from the unchanged originals.

Usage: python -m app.rebuild_passages [FILE_ID ...]

Without file IDs, every PDF, Word and text file is rebuilt. Use it after extraction
improves, and for text files uploaded before passages existed.
"""

import argparse
import sys
import uuid

from sqlalchemy.orm import Session

from app.config import Settings
from app.database.connection import create_db_engine
from app.database.models import ProjectFile
from app.database.repositories import FileRepository
from app.ingestion.parsers import EXTRACTORS
from app.ingestion.service import IngestionService
from app.ingestion.storage import LocalOriginalStorage


def main(arguments: list[str] | None = None, settings: Settings | None = None) -> int:
    parser = argparse.ArgumentParser(description="Rebuild document passages")
    parser.add_argument("file_id", nargs="*", type=uuid.UUID)
    args = parser.parse_args(arguments)
    settings = settings or Settings()
    engine = create_db_engine(settings.database_url)
    storage = LocalOriginalStorage(settings.storage_dir)

    failed = 0
    with Session(engine) as session:
        file_ids = args.file_id or FileRepository(session).ids_of_type(EXTRACTORS)
    for file_id in file_ids:
        with Session(engine, expire_on_commit=False) as session:
            record = session.get(ProjectFile, file_id)
            if record is None or record.file_type not in EXTRACTORS:
                result = "not a document"
            elif IngestionService(
                settings, storage, FileRepository(session)
            ).rebuild_passages(record):
                result = "rebuilt"
            else:
                result = "FAILED"
        failed += result != "rebuilt"
        print(f"{file_id} {result}")
    engine.dispose()
    print(f"{len(file_ids) - failed} rebuilt, {failed} failed")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
