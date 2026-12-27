"""Versioned experimental methodology: drafting, review and activation."""

import logging
import uuid
from collections.abc import Collection, Iterator, Sequence
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import timedelta

from sqlalchemy.orm import Session

from app.database.brain_repositories import ExperimentRepository, MethodologyRepository
from app.database.models import (
    MethodologyRequirement,
    MethodologyStatus,
    MethodologyVersion,
    ProjectFile,
    RequirementKind,
    RequirementOrigin,
    ReviewStatus,
    utc_now,
)
from app.database.repositories import FileRepository
from app.project_brain.candidates import find_candidates, requirement_key
from app.project_brain.errors import ConflictError, InvalidError, NotFoundError
from app.project_brain.requirements import check_value, conflicting_kinds
from app.project_brain.transactions import transaction

# Log IDs only: requirement content may be sensitive research information.
logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class VersionRef:
    """Locates a version. Every lookup starts from the authorised project."""

    project_id: uuid.UUID
    experiment_id: uuid.UUID
    number: int


@dataclass(frozen=True)
class RequirementView:
    requirement: MethodologyRequirement
    source_file: ProjectFile | None
    latest_source_version: int | None


@dataclass(frozen=True)
class MethodologyView:
    version: MethodologyVersion
    requirements: list[RequirementView]


@dataclass(frozen=True)
class SuggestionResult:
    added: list[RequirementView]
    already_present: int  # found, but the draft has it already, even if rejected
    skipped_sections: list[str]


class MethodologyService:
    """Callers must already have checked access to the project."""

    def __init__(self, session: Session):
        self._session = session
        self._experiments = ExperimentRepository(session)
        self._methodologies = MethodologyRepository(session)
        self._files = FileRepository(session)

    # Reading

    def get_verified(
        self, project_id: uuid.UUID, experiment_id: uuid.UUID
    ) -> MethodologyView:
        """The active version with verified requirements only.

        This is what methodology validation should use.
        """
        view = self.find_verified(project_id, experiment_id)
        if view is None:
            raise NotFoundError(
                "no_active_methodology", "This experiment has no active methodology."
            )
        return view

    def find_verified(
        self, project_id: uuid.UUID, experiment_id: uuid.UUID
    ) -> MethodologyView | None:
        """Like ``get_verified``, but None if no version is active."""
        self._require_experiment(project_id, experiment_id)
        active = self._methodologies.get_active(experiment_id)
        return self._view(active, only=ReviewStatus.VERIFIED) if active else None

    def get_all_verified(self, project_id: uuid.UUID) -> dict[uuid.UUID, MethodologyView]:
        """Like ``get_verified``, for every experiment that has an active version."""
        versions = self._methodologies.list_active(project_id)
        requirements = self._methodologies.list_requirements(*(v.id for v in versions))
        views = self._views(
            [r for r in requirements if r.review_status is ReviewStatus.VERIFIED]
        )
        return {
            version.experiment_id: MethodologyView(
                version,
                [v for v in views if v.requirement.methodology_version_id == version.id],
            )
            for version in versions
        }

    def requirement_views(
        self, ids: Collection[uuid.UUID]
    ) -> dict[uuid.UUID, RequirementView]:
        """Requirements by ID. The IDs must come from an authorised record."""
        views = self._views(self._methodologies.requirements_by_id(ids))
        return {view.requirement.id: view for view in views}

    def list_versions(
        self, project_id: uuid.UUID, experiment_id: uuid.UUID
    ) -> Sequence[MethodologyVersion]:
        self._require_experiment(project_id, experiment_id)
        return self._methodologies.list_versions(experiment_id)

    def get_version(self, ref: VersionRef) -> MethodologyView:
        return self._view(self._require_version(ref))

    def get_verified_version(self, ref: VersionRef) -> MethodologyView:
        """The verified requirements of one version, such as the one a run used."""
        return self._view(self._require_version(ref), only=ReviewStatus.VERIFIED)

    # Drafting

    def create_draft(
        self, project_id: uuid.UUID, experiment_id: uuid.UUID, *, user_id: str
    ) -> MethodologyView:
        """Start a draft, copying verified requirements from the active version."""
        self._require_experiment(project_id, experiment_id)
        draft = MethodologyVersion(
            experiment_id=experiment_id,
            version=self._methodologies.latest_number(experiment_id) + 1,
            status=MethodologyStatus.DRAFT,
            created_by=user_id,
        )
        with transaction(
            self._session,
            "draft_exists",
            "This experiment already has a draft. Edit or activate it.",
        ):
            self._methodologies.add(draft)
            active = self._methodologies.get_active(experiment_id)
            if active:
                self._copy_verified(active, draft)
        logger.info("Draft created experiment=%s id=%s", experiment_id, draft.id)
        return self._view(draft)

    def add_requirement(
        self,
        ref: VersionRef,
        *,
        kind: RequirementKind,
        value: object,
        origin: RequirementOrigin,
        source_file_id: uuid.UUID | None,
        source_page: int | None,
        source_section: str | None,
        user_id: str,
    ) -> RequirementView:
        source = {
            "source_file_id": source_file_id,
            "source_page": source_page,
            "source_section": source_section,
        }
        with self._editing(ref) as draft:
            self._check_source(ref.project_id, origin, **source)
            requirement = MethodologyRequirement(
                methodology_version_id=draft.id,
                kind=kind,
                value=check_value(kind, value),
                origin=origin,
                created_by=user_id,
                **source,
            )
            _set_initial_review(requirement, user_id)
            self._methodologies.add(requirement)
        return self._views([requirement])[0]

    def suggest_requirements(
        self, ref: VersionRef, source_file_id: uuid.UUID, *, user_id: str
    ) -> SuggestionResult:
        """Add requirements found in a document's text to a draft, for review.

        Nothing already in the draft is changed.
        """
        added = []
        with self._editing(ref) as draft:
            self._check_source(
                ref.project_id,
                RequirementOrigin.EXTRACTED,
                source_file_id=source_file_id,
                source_page=None,
                source_section=None,
            )
            passages = self._files.all_passages(source_file_id)
            if not passages:
                raise InvalidError(
                    "no_extracted_text",
                    "No text has been extracted from this file. Use a PDF, Word or "
                    "text file that was read successfully.",
                )
            search = find_candidates(passages)
            present = {
                requirement_key(r.kind, r.value)
                for r in self._methodologies.list_requirements(draft.id)
            }
            now = utc_now()
            for candidate in search.candidates:
                if candidate.key in present:
                    continue
                requirement = MethodologyRequirement(
                    methodology_version_id=draft.id,
                    kind=candidate.kind,
                    value=candidate.value,
                    origin=RequirementOrigin.EXTRACTED,
                    source_file_id=source_file_id,
                    source_page=candidate.page,
                    source_section=candidate.section,
                    source_quote=candidate.quote,
                    created_by=user_id,
                    # Requirements are listed by time, so this keeps document order.
                    created_at=now + timedelta(microseconds=len(added)),
                )
                _set_initial_review(requirement, user_id)
                self._methodologies.add(requirement)
                added.append(requirement)
        logger.info(
            "Suggested requirements version=%s file=%s added=%d",
            draft.id, source_file_id, len(added),
        )
        return SuggestionResult(
            self._views(added),
            len(search.candidates) - len(added),
            search.skipped_sections,
        )

    def update_requirement(
        self, ref: VersionRef, requirement_id: uuid.UUID, changes: dict, *, user_id: str
    ) -> RequirementView:
        """Apply ``changes`` (value and/or source fields) to a draft requirement.

        Any earlier review no longer applies to the changed content, so the
        requirement returns to the status it would have if newly added.
        """
        if not changes:
            raise InvalidError("no_changes", "Provide at least one field to change.")
        with self._editing(ref) as draft:
            requirement = self._require_requirement(draft, requirement_id)
            source = {
                "source_file_id": requirement.source_file_id,
                "source_page": requirement.source_page,
                "source_section": requirement.source_section,
            }
            if changes.get("source_file_id", source["source_file_id"]) != (
                source["source_file_id"]
            ):
                # The old page and section describe a different file.
                source = dict.fromkeys(source)
                requirement.source_quote = None
            source |= {field: changes[field] for field in source if field in changes}
            # Check before assigning, so the database never sees a bad reference.
            self._check_source(ref.project_id, requirement.origin, **source)
            if "value" in changes:
                requirement.value = check_value(requirement.kind, changes["value"])
            for field, new_value in source.items():
                setattr(requirement, field, new_value)
            _set_initial_review(requirement, user_id)
        return self._views([requirement])[0]

    def delete_requirement(self, ref: VersionRef, requirement_id: uuid.UUID) -> None:
        with self._editing(ref) as draft:
            self._methodologies.delete_requirement(
                self._require_requirement(draft, requirement_id)
            )

    # Review and activation

    def review_requirement(
        self,
        ref: VersionRef,
        requirement_id: uuid.UUID,
        decision: ReviewStatus,
        *,
        user_id: str,
    ) -> RequirementView:
        with self._editing(ref) as draft:
            requirement = self._require_requirement(draft, requirement_id)
            _set_review(requirement, decision, user_id)
        logger.info("Reviewed requirement=%s as %s", requirement_id, decision.value)
        return self._views([requirement])[0]

    def activate(self, ref: VersionRef, *, user_id: str) -> MethodologyView:
        """Make a draft active and archive its predecessor, in one transaction."""
        with self._editing(ref) as draft:
            self._check_ready(draft)
            previous = self._methodologies.get_active(ref.experiment_id)
            if previous:
                previous.status = MethodologyStatus.ARCHIVED
                self._session.flush()  # free the "one active version" slot first
            draft.status = MethodologyStatus.ACTIVE
            draft.activated_by = user_id
            draft.activated_at = utc_now()
        logger.info("Activated experiment=%s id=%s", ref.experiment_id, draft.id)
        return self._view(draft)

    # Helpers

    @contextmanager
    def _editing(self, ref: VersionRef) -> Iterator[MethodologyVersion]:
        """The only way to change a version: locks it and insists it is a draft."""
        with transaction(
            self._session,
            "edit_conflict",
            "The methodology changed at the same time. Try again.",
        ):
            version = self._require_version(ref)
            if not self._methodologies.lock_draft(version.id):
                raise ConflictError(
                    "version_not_editable",
                    "Only drafts can be changed. Create a new draft instead.",
                )
            yield version

    def _check_ready(self, draft: MethodologyVersion) -> None:
        requirements = self._methodologies.list_requirements(draft.id)
        if any(r.review_status is ReviewStatus.SUGGESTED for r in requirements):
            raise ConflictError(
                "unreviewed_requirements",
                "Verify or reject every suggested requirement first.",
            )
        verified = [r for r in requirements if r.review_status is ReviewStatus.VERIFIED]
        if not verified:
            raise ConflictError(
                "no_verified_requirements", "Add at least one verified requirement."
            )
        if conflicts := conflicting_kinds((r.kind, r.value) for r in verified):
            names = ", ".join(kind.value for kind in conflicts)
            raise ConflictError(
                "conflicting_requirements",
                f"More than one verified requirement describes the same thing: {names}.",
            )

    def _copy_verified(
        self, source: MethodologyVersion, target: MethodologyVersion
    ) -> None:
        for original in self._methodologies.list_requirements(source.id):
            if original.review_status is not ReviewStatus.VERIFIED:
                continue
            self._methodologies.add(
                MethodologyRequirement(
                    methodology_version_id=target.id,
                    kind=original.kind,
                    value=original.value,
                    origin=original.origin,
                    source_file_id=original.source_file_id,
                    source_page=original.source_page,
                    source_section=original.source_section,
                    source_quote=original.source_quote,
                    review_status=original.review_status,
                    reviewed_by=original.reviewed_by,
                    reviewed_at=original.reviewed_at,
                    created_by=original.created_by,
                    created_at=original.created_at,
                )
            )

    def _check_source(
        self,
        project_id: uuid.UUID,
        origin: RequirementOrigin,
        *,
        source_file_id: uuid.UUID | None,
        source_page: int | None,
        source_section: str | None,
    ) -> None:
        if source_file_id is None:
            if source_page or source_section:
                raise InvalidError(
                    "source_file_required", "A page or section needs a source file."
                )
            if origin is RequirementOrigin.EXTRACTED:
                raise InvalidError(
                    "source_file_required",
                    "Extracted requirements must name their source file.",
                )
        elif self._files.get(project_id, source_file_id) is None:
            # Same answer for "missing" and "in another project".
            raise InvalidError(
                "source_file_not_found", "The source file is not in this project."
            )

    def _require_experiment(
        self, project_id: uuid.UUID, experiment_id: uuid.UUID
    ) -> None:
        if self._experiments.get(project_id, experiment_id) is None:
            raise NotFoundError("experiment_not_found", "Experiment not found.")

    def _require_version(self, ref: VersionRef) -> MethodologyVersion:
        self._require_experiment(ref.project_id, ref.experiment_id)
        version = self._methodologies.get_version(ref.experiment_id, ref.number)
        if version is None:
            raise NotFoundError(
                "methodology_version_not_found", "Methodology version not found."
            )
        return version

    def _require_requirement(
        self, version: MethodologyVersion, requirement_id: uuid.UUID
    ) -> MethodologyRequirement:
        requirement = self._methodologies.get_requirement(version.id, requirement_id)
        if requirement is None:
            raise NotFoundError("requirement_not_found", "Requirement not found.")
        return requirement

    def _view(
        self, version: MethodologyVersion, only: ReviewStatus | None = None
    ) -> MethodologyView:
        requirements = self._methodologies.list_requirements(version.id)
        if only:
            requirements = [r for r in requirements if r.review_status is only]
        return MethodologyView(version, self._views(requirements))

    def _views(
        self, requirements: Sequence[MethodologyRequirement]
    ) -> list[RequirementView]:
        files = self._files.with_latest_versions(
            r.source_file_id for r in requirements if r.source_file_id
        )
        return [
            RequirementView(r, *files.get(r.source_file_id, (None, None)))
            for r in requirements
        ]


def _set_initial_review(requirement: MethodologyRequirement, user_id: str) -> None:
    """A researcher's own entry is verified; an extracted one needs review."""
    if requirement.origin is RequirementOrigin.MANUAL:
        _set_review(requirement, ReviewStatus.VERIFIED, user_id)
    else:
        requirement.review_status = ReviewStatus.SUGGESTED
        requirement.reviewed_by = None
        requirement.reviewed_at = None


def _set_review(
    requirement: MethodologyRequirement, status: ReviewStatus, user_id: str
) -> None:
    requirement.review_status = status
    requirement.reviewed_by = user_id
    requirement.reviewed_at = utc_now()
