"""Project Brain documents and their review: the frontend's ``DocumentService``."""

import uuid
from typing import Annotated

from fastapi import APIRouter, File, Form, UploadFile
from fastapi.responses import StreamingResponse

from app.api.dependencies import CurrentUserId, DocumentDep, OwnProject
from app.api.v1 import files
from app.api.v1.document_schemas import (
    DecisionInput,
    DocumentDetails,
    DocumentRecord,
    DocumentSummary,
    RequirementInput,
)
from app.database.models import DocumentCategory

router = APIRouter(prefix="/projects/{project_id}/documents", tags=["v1 documents"])


@router.get("")
def list_documents(
    project_id: OwnProject, documents: DocumentDep
) -> list[DocumentSummary]:
    """Every version of every document, the newest upload first."""
    return [DocumentSummary.from_view(view) for view in documents.list(project_id)]


@router.post("", status_code=201)
def upload_document(
    project_id: OwnProject,
    user_id: CurrentUserId,
    documents: DocumentDep,
    file: Annotated[UploadFile, File()],
    category: Annotated[DocumentCategory, Form()],
    # Left out for a document about the whole project.
    experiment_id: Annotated[uuid.UUID | None, Form(alias="experimentId")] = None,
) -> DocumentRecord:
    """Answers once the file is stored. Its status shows when it has been processed."""
    with files.receive(file) as incoming:
        view = documents.upload(
            project_id,
            incoming,
            category=category,
            experiment_id=experiment_id,
            user_id=user_id,
        )
    return DocumentRecord.from_view(view)


@router.get("/{document_id}")
def get_document(
    project_id: OwnProject, document_id: uuid.UUID, documents: DocumentDep
) -> DocumentDetails:
    return DocumentDetails.from_view(documents.get(project_id, document_id))


@router.delete("/{document_id}", status_code=204)
def remove_document(
    project_id: OwnProject,
    document_id: uuid.UUID,
    user_id: CurrentUserId,
    documents: DocumentDep,
) -> None:
    documents.remove(project_id, document_id, user_id=user_id)


@router.post("/{document_id}/reprocess")
def reprocess_document(
    project_id: OwnProject,
    document_id: uuid.UUID,
    user_id: CurrentUserId,
    documents: DocumentDep,
) -> DocumentDetails:
    view = documents.reprocess(project_id, document_id, user_id=user_id)
    return DocumentDetails.from_view(view)


@router.get("/{document_id}/original")
def download_original(
    project_id: OwnProject, document_id: uuid.UUID, documents: DocumentDep
) -> StreamingResponse:
    return files.send(*documents.open_original(project_id, document_id))


@router.post("/{document_id}/requirements", status_code=201)
def add_requirement(
    project_id: OwnProject,
    document_id: uuid.UUID,
    user_id: CurrentUserId,
    documents: DocumentDep,
    body: RequirementInput,
) -> DocumentDetails:
    view = documents.add_requirement(
        project_id, document_id, **dict(body), user_id=user_id
    )
    return DocumentDetails.from_view(view)


@router.put("/{document_id}/requirements/{requirement_id}")
def decide_requirement(
    project_id: OwnProject,
    document_id: uuid.UUID,
    requirement_id: uuid.UUID,
    user_id: CurrentUserId,
    documents: DocumentDep,
    body: DecisionInput,
) -> DocumentDetails:
    view = documents.decide_requirement(
        project_id, document_id, requirement_id, body.decision, user_id=user_id
    )
    return DocumentDetails.from_view(view)


@router.post("/{document_id}/verify")
def verify_document(
    project_id: OwnProject,
    document_id: uuid.UUID,
    user_id: CurrentUserId,
    documents: DocumentDep,
) -> DocumentDetails:
    view = documents.verify(project_id, document_id, user_id=user_id)
    return DocumentDetails.from_view(view)
