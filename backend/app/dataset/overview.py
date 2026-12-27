"""Everything the Dataset Overview screen shows for one version. Read-only.

Column mappings and the Research Set don't exist here yet, so every column is unmapped.
"""

import uuid
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.database.models import (
    DatasetStatus,
    Document,
    DocumentCategory,
    DocumentRequirement,
    DocumentStatus,
    ProjectFile,
    RequirementDecision,
    RequirementType,
)
from app.dataset.profile import TableProfile
from app.dataset.versions import DataRow, DatasetVersionService, VersionView
from app.documents.statements import list_variables
from app.project_brain.errors import BrainError
from app.workspace.service import MethodologyRef

PREVIEW_ROWS = 15


@dataclass(frozen=True)
class LogEntry:
    id: str
    kind: str  # "system", "researcher" or "not_performed"
    description: str
    occurred_at: datetime


@dataclass(frozen=True)
class ReadinessItem:
    step: str
    complete: bool
    detail: str


@dataclass(frozen=True)
class DatasetOverview:
    version: VersionView
    versions: Sequence[int]
    profile: TableProfile | None
    preview: Sequence[DataRow]
    error: str | None
    methodologies: list[MethodologyRef]
    methodology: MethodologyRef | None
    unverified_methodology: MethodologyRef | None
    variables: list[str]
    log: list[LogEntry]
    readiness: list[ReadinessItem]


class DatasetOverviewService:
    """Callers must already have checked access to the project."""

    def __init__(self, session: Session, versions: DatasetVersionService):
        self._session = session
        self._versions = versions

    def get(
        self,
        project_id: uuid.UUID,
        dataset_id: uuid.UUID,
        version: int,
        *,
        methodology_id: uuid.UUID | None,
    ) -> DatasetOverview:
        """An unknown ``methodology_id`` is ignored, as in the frontend."""
        view = self._versions.get(project_id, dataset_id, version)
        profile, preview, error = view.profile, [], None
        if profile:
            try:
                preview = self._versions.read_rows(view, start=0, count=PREVIEW_ROWS)
            except BrainError as problem:  # such as an original that is gone
                profile, error = None, problem.message
        elif view.version.status is DatasetStatus.FAILED:
            error = view.version.failure_reason

        documents = self._methodology_documents(view)
        verified = [ref for ref, _ in documents if ref.verified]
        chosen = next(
            (ref for ref in verified if ref.document_id == methodology_id),
            verified[0] if verified else None,
        )
        unverified = next(
            (ref for ref, status in documents if status is DocumentStatus.NEEDS_REVIEW),
            None,
        )
        return DatasetOverview(
            version=view,
            versions=self._versions.version_numbers(dataset_id),
            profile=profile,
            preview=preview,
            error=error,
            methodologies=verified,
            methodology=chosen,
            unverified_methodology=unverified,
            variables=self._variables(chosen.document_id) if chosen else [],
            log=_log(view.file, profile),
            readiness=_readiness(profile, chosen, unverified),
        )

    def _methodology_documents(
        self, view: VersionView
    ) -> list[tuple[MethodologyRef, DocumentStatus]]:
        """Those that apply to the dataset's experiment, the newest first."""
        rows = self._session.execute(
            select(Document, ProjectFile)
            .join(ProjectFile, ProjectFile.id == Document.file_id)
            .where(
                Document.project_id == view.dataset.project_id,
                Document.category == DocumentCategory.METHODOLOGY,
                or_(
                    Document.experiment_id.is_(None),
                    Document.experiment_id == view.dataset.experiment_id,
                ),
            )
            .order_by(ProjectFile.uploaded_at.desc(), Document.id)
        )
        return [
            (
                MethodologyRef(
                    document_id=document.id,
                    filename=file.original_filename,
                    version=file.version,
                    verified=document.verified is True,
                ),
                document.status,
            )
            for document, file in rows
        ]

    def _variables(self, document_id: uuid.UUID) -> list[str]:
        statements = self._session.scalars(
            select(DocumentRequirement.statement)
            .where(
                DocumentRequirement.document_id == document_id,
                DocumentRequirement.kind == RequirementType.REQUIRED_VARIABLES,
                DocumentRequirement.decision == RequirementDecision.CONFIRMED,
            )
            .order_by(DocumentRequirement.position)
        )
        names = (name for text in statements for name in list_variables(text))
        return list(dict.fromkeys(names))


def _log(file: ProjectFile, profile: TableProfile | None) -> list[LogEntry]:
    """What was done, and what was deliberately not done."""
    if profile is None:
        return []
    entries = [
        ("system", f"Created a working copy of {file.original_filename}"),
        (
            "system",
            f"Read {_count(profile.row_count, 'row')} and "
            f"{_count(len(profile.columns), 'column')}",
        ),
        (
            "not_performed",
            f"Missing values were not filled in ({profile.missing_values} found)",
        ),
        (
            "not_performed",
            f"Repeated rows were not removed ({profile.duplicate_rows} found)",
        ),
        ("not_performed", "Units were not converted"),
        ("not_performed", "Unusual values were not corrected"),
    ]
    if profile.skipped_rows:
        skipped = _count(profile.skipped_rows, "row")
        entries.insert(2, ("system", f"Skipped {skipped} without any values"))
    if profile.missing_results:
        formulas = _count(profile.missing_results, "formula")
        entries.append(
            (
                "not_performed",
                f"{formulas} without a saved result could not be read, and shown as "
                "missing. Save the file in Excel and upload it as a new version",
            )
        )
    return [
        LogEntry(f"auto-{number}", kind, description, file.uploaded_at)
        for number, (kind, description) in enumerate(entries)
    ]


def _readiness(
    profile: TableProfile | None,
    methodology: MethodologyRef | None,
    unverified: MethodologyRef | None,
) -> list[ReadinessItem]:
    is_read = profile is not None
    methodology_detail = "None applies to this experiment"
    if methodology:
        methodology_detail = f"{methodology.filename} v{methodology.version}"
    elif unverified:
        methodology_detail = f"{unverified.filename} is not verified yet"
    return [
        ReadinessItem(
            "inspection",
            is_read,
            f"{_count(len(profile.columns), 'column')} inspected"
            if profile
            else "Not available for this file",
        ),
        ReadinessItem(
            "mappings",
            False,
            "0 columns confirmed" if methodology else "Needs verified methodology",
        ),
        ReadinessItem(
            "preparation",
            is_read,
            "Working copy created, no values changed" if is_read else "No working copy",
        ),
        ReadinessItem("methodology", methodology is not None, methodology_detail),
        ReadinessItem("research_set", False, "Not prepared yet"),
    ]


def _count(number: int, noun: str) -> str:
    return f"{number:,} {noun if number == 1 else noun + 's'}"
