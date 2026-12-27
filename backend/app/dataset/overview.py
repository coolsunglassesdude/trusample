"""Everything the Dataset Overview screen shows for one version. Read-only."""

import uuid
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime

from app.database.models import DatasetStatus, PreparationEntry, ProjectFile
from app.dataset.profile import TableProfile
from app.dataset.research_set import ResearchSetService, ResearchSetView
from app.dataset.variable_mapping import MethodologyChoice, VariableMappingService
from app.dataset.versions import DataRow, DatasetVersionService, VersionView
from app.project_brain.errors import BrainError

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
    choice: MethodologyChoice
    log: list[LogEntry]
    research_set: ResearchSetView | None
    readiness: list[ReadinessItem]


class DatasetOverviewService:
    """Callers must already have checked access to the project."""

    def __init__(
        self,
        versions: DatasetVersionService,
        mappings: VariableMappingService,
        research_sets: ResearchSetService,
    ):
        self._versions = versions
        self._mappings = mappings
        self._research_sets = research_sets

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

        columns = [column.name for column in profile.columns] if profile else []
        choice = self._mappings.choose(view, columns, methodology_id)
        research_set = self._research_sets.get(view.version.id)
        entries = self._versions.log_entries(view.version.id)
        return DatasetOverview(
            version=view,
            versions=self._versions.version_numbers(dataset_id),
            profile=profile,
            preview=preview,
            error=error,
            choice=choice,
            log=_log(view.file, profile, entries),
            research_set=research_set,
            readiness=_readiness(profile, choice, research_set),
        )


def _log(
    file: ProjectFile, profile: TableProfile | None, decided: Sequence[PreparationEntry]
) -> list[LogEntry]:
    """What was done, what was deliberately not done, and what the researcher did."""
    automatic = _automatic(file, profile) if profile else []
    return [
        LogEntry(f"auto-{number}", kind, description, file.uploaded_at)
        for number, (kind, description) in enumerate(automatic)
    ] + [
        LogEntry(str(entry.id), "researcher", entry.description, entry.occurred_at)
        for entry in decided
    ]


def _automatic(file: ProjectFile, profile: TableProfile) -> list[tuple[str, str]]:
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
    return entries


def _readiness(
    profile: TableProfile | None,
    choice: MethodologyChoice,
    research_set: ResearchSetView | None,
) -> list[ReadinessItem]:
    is_read = profile is not None
    methodology, unverified = choice.methodology, choice.unverified
    confirmed, undecided = len(choice.confirmed), len(choice.undecided)
    mapping_detail = f"{_count(confirmed, 'column')} confirmed"
    if not methodology:
        mapping_detail = "Needs verified methodology"
    elif undecided:
        mapping_detail = f"{_count(undecided, 'column')} waiting for you"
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
            methodology is not None and not undecided and confirmed > 0,
            mapping_detail,
        ),
        ReadinessItem(
            "preparation",
            is_read,
            "Working copy created, no values changed" if is_read else "No working copy",
        ),
        ReadinessItem("methodology", methodology is not None, methodology_detail),
        ReadinessItem(
            "research_set",
            research_set is not None,
            _count(len(research_set.passages), "passage")
            if research_set
            else "Not prepared yet",
        ),
    ]


def _count(number: int, noun: str) -> str:
    return f"{number:,} {noun if number == 1 else noun + 's'}"
