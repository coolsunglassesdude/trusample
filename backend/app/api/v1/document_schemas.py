"""Bodies for documents and requirements, as in the frontend's ``src/types/document.ts``."""

import uuid
from typing import Annotated

from pydantic import AfterValidator

from app.api.v1.schemas import Schema, Timestamp, text_up_to
from app.database.models import (
    DocumentCategory,
    DocumentStatus,
    RequirementDecision,
    RequirementType,
)
from app.documents.service import DocumentDetailsView, DocumentView
from app.documents.suggestions import MAX_STATEMENT_CHARACTERS


def _check_statement(value: str) -> str:
    if not value:
        raise ValueError("Describe the requirement.")
    return value


class RequirementInput(Schema):
    kind: RequirementType
    statement: Annotated[
        text_up_to(MAX_STATEMENT_CHARACTERS), AfterValidator(_check_statement)
    ]


class DecisionInput(Schema):
    decision: RequirementDecision


class RequirementRecord(Schema):
    id: uuid.UUID
    kind: RequirementType
    statement: str
    source: str | None
    decision: RequirementDecision


class DocumentRecord(Schema):
    id: uuid.UUID
    project_id: uuid.UUID
    experiment_id: uuid.UUID | None
    category: DocumentCategory
    filename: str
    version: int
    size_bytes: int
    uploaded_at: Timestamp
    status: DocumentStatus
    failure_reason: str | None
    verified: bool | None

    @staticmethod
    def fields_of(view: DocumentView) -> dict:
        document, file = view.document, view.file
        return {
            "id": document.id,
            "project_id": document.project_id,
            "experiment_id": document.experiment_id,
            "category": document.category,
            "filename": file.original_filename,
            "version": file.version,
            "size_bytes": file.size_bytes,
            "uploaded_at": file.uploaded_at,
            "status": document.status,
            "failure_reason": document.failure_reason,
            "verified": document.verified,
        }

    @classmethod
    def from_view(cls, view: DocumentView) -> "DocumentRecord":
        return cls(**cls.fields_of(view))


class DocumentSummary(DocumentRecord):
    experiment_name: str | None
    run_count: int

    @staticmethod
    def fields_of(view: DocumentView) -> dict:
        return {
            **DocumentRecord.fields_of(view),
            "experiment_name": view.experiment_name,
            "run_count": view.run_count,
        }


class DocumentDetails(DocumentSummary):
    requirements: list[RequirementRecord]

    @staticmethod
    def fields_of(view: DocumentDetailsView) -> dict:
        return {**DocumentSummary.fields_of(view), "requirements": view.requirements}
