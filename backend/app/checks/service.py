"""Validation runs: choosing checks, running them in the background, and the results.

A run belongs to one version of a dataset and at most one verified methodology. It keeps
its own copy of the confirmed columns, and is never changed once it has finished. What a
researcher thinks of a finding is stored apart from the finding.

``validation/service.py`` does this for the first endpoints.
"""

import logging
import re
import uuid
from collections import Counter
from collections.abc import Collection, Iterable, Mapping, Sequence
from dataclasses import dataclass

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.activity.log import record_activity
from app.checks import general, methodology
from app.checks.table import CheckedTable, Found, read_table
from app.checks.variables import CheckedData, Requirement
from app.config import Settings
from app.database.models import (
    ActivityType,
    DatasetRun,
    DatasetStatus,
    DatasetVersion,
    Document,
    DocumentRequirement,
    Experiment,
    FindingReview,
    FindingReviewStatus,
    NamedDataset,
    Project,
    ProjectFile,
    RequirementDecision,
    RequirementType,
    RunFinding,
    RunStatus,
    Severity,
    ValidationType,
    run_code,
    utc_now,
)
from app.database.numbers import next_number
from app.dataset.reading import Table
from app.dataset.research_set import PassageView, ResearchSetService, search_terms
from app.dataset.variable_mapping import MethodologyChoice, VariableMappingService
from app.dataset.versions import DataRow, DatasetVersionService, VersionView
from app.ingestion.storage import OriginalStorage
from app.jobs.queue import JobFailure, JobKind, JobQueue
from app.project_brain.errors import ConflictError, InvalidError, NotFoundError
from app.project_brain.transactions import transaction
from app.usage import UsageLimits
from app.workspace.service import MethodologyRef

# Log IDs only: names, values and findings may be sensitive research information.
logger = logging.getLogger(__name__)

VALIDATE_DATASET = "validate_dataset"  # migration 0015 knows this name too
# Increase it when a change to a rule can change what is found.
RULE_SET_VERSION = 1

METHODOLOGY_CHECKS = tuple(kind.value for kind in RequirementType)
CHECKS = (*general.GENERAL_CHECKS, *METHODOLOGY_CHECKS)

_ACTIVE = (RunStatus.QUEUED, RunStatus.RUNNING)
# Checks whose findings can have an explanation in the research context.
_WITH_CONTEXT = {"range_logic", "statistical_anomalies", "expected_ranges"}
RELATED_RESEARCH = "Related research context"  # the label of that evidence
_MAX_PASSAGES = 3
MAX_AFFECTED_ROWS = 200
_START_ATTEMPTS = 5


@dataclass(frozen=True)
class SetupView:
    version: VersionView
    choice: MethodologyChoice
    covered: list[RequirementType]
    # Why an engine can't run, or None if it can.
    general_blocked: str | None
    methodology_blocked: str | None


@dataclass(frozen=True)
class RunView:
    run: DatasetRun
    project_name: str
    dataset: NamedDataset
    version: int
    experiment_name: str
    methodology: MethodologyRef | None


@dataclass(frozen=True)
class FindingView:
    id: str  # such as VR-0001-F01
    finding: RunFinding
    requirement: DocumentRequirement | None
    review: FindingReviewStatus


@dataclass(frozen=True)
class ResultsView:
    run: RunView
    findings: list[FindingView]


def is_general(check: str) -> bool:
    return check in general.GENERAL_CHECKS


class DatasetRunService:
    """Callers must already have checked access to the project."""

    def __init__(
        self,
        session: Session,
        versions: DatasetVersionService,
        mappings: VariableMappingService,
        research_sets: ResearchSetService,
        jobs: JobQueue,
        usage: UsageLimits,
    ):
        self._session = session
        self._versions = versions
        self._mappings = mappings
        self._research_sets = research_sets
        self._jobs = jobs
        self._usage = usage

    # Starting

    def setup(
        self,
        project_id: uuid.UUID,
        dataset_id: uuid.UUID,
        version: int,
        methodology_id: uuid.UUID | None,
    ) -> SetupView:
        view = self._versions.get(project_id, dataset_id, version)
        return self._setup(view, methodology_id)

    def _setup(
        self,
        view: VersionView,
        methodology_id: uuid.UUID | None,
        *,
        strict: bool = False,
    ) -> SetupView:
        profile = view.profile
        columns = [column.name for column in profile.columns] if profile else []
        choice = self._mappings.choose(view, columns, methodology_id, strict=strict)
        kinds = {r.kind for r in self._requirements(choice.methodology)}

        blocked = None
        if view.version.status is DatasetStatus.PROCESSING:
            blocked = "This dataset is still being processed."
        elif profile is None:
            blocked = view.version.failure_reason or "The file could not be read."
        return SetupView(
            version=view,
            choice=choice,
            covered=[kind for kind in RequirementType if kind in kinds],
            general_blocked=blocked,
            methodology_blocked=blocked or _why_no_methodology(choice),
        )

    def start(
        self,
        project_id: uuid.UUID,
        dataset_id: uuid.UUID,
        version: int,
        *,
        methodology_id: uuid.UUID | None,
        type: ValidationType,
        checks: Collection[str],
        user_id: str,
    ) -> RunView:
        """Save a new run and queue its work. Earlier runs are never changed."""
        for attempt in range(1, _START_ATTEMPTS + 1):
            view = self._versions.get(project_id, dataset_id, version)
            try:
                with self._versions.preparing(view):
                    run = self._add(view, methodology_id, type, checks, user_id)
                break
            except ConflictError as error:
                # Another dataset's run may have taken the same number.
                if error.code != "edit_conflict" or attempt == _START_ATTEMPTS:
                    raise
        logger.info(
            "Validation run queued id=%s version=%s methodology=%s",
            run.id,
            run.version_id,
            run.document_id,
        )
        return self.get(project_id, run_code(run.number))

    def _add(
        self,
        view: VersionView,
        methodology_id: uuid.UUID | None,
        type: ValidationType,
        checks: Collection[str],
        user_id: str,
    ) -> DatasetRun:
        uses_general = type is not ValidationType.METHODOLOGY
        uses_methodology = type is not ValidationType.GENERAL
        setup = self._setup(view, methodology_id, strict=uses_methodology)
        # A blocked file blocks the methodology too, with the same reason.
        reason = setup.general_blocked or (
            setup.methodology_blocked if uses_methodology else None
        )
        if reason:
            raise InvalidError("validation_blocked", reason)
        allowed = {kind.value for kind in setup.covered} if uses_methodology else set()
        if uses_general:
            allowed |= set(general.GENERAL_CHECKS)
        enabled = [check for check in CHECKS if check in allowed and check in checks]
        if not enabled:
            raise InvalidError("no_checks", "Turn on at least one check.")
        active = select(DatasetRun.id).where(
            DatasetRun.version_id == view.version.id, DatasetRun.status.in_(_ACTIVE)
        )
        if self._session.scalar(active.limit(1)):
            raise ConflictError(
                "run_active", "This dataset version is already being validated."
            )
        chosen = setup.choice.methodology if uses_methodology else None
        run = DatasetRun(
            id=uuid.uuid4(),
            number=next_number(self._session, DatasetRun),
            project_id=view.dataset.project_id,
            version_id=view.version.id,
            document_id=chosen and chosen.document_id,
            type=type,
            status=RunStatus.QUEUED,
            checks=_progress(enabled, {}),
            mappings=[
                {"column": link.column, "variable": link.variable}
                for link in setup.choice.confirmed
            ]
            if uses_methodology
            else [],
            rule_set_version=RULE_SET_VERSION,
            started_by=user_id,
            started_at=utc_now(),
        )
        self._session.add(run)
        self._jobs.add(
            self._session, VALIDATE_DATASET, {"run_id": str(run.id)}, user_id=user_id
        )
        self._usage.add_run(user_id)
        return run

    # Reading

    def list(self, project_id: uuid.UUID) -> Sequence[RunView]:
        """The newest first, including runs that have not finished."""
        rows = self._session.execute(
            _VIEW.where(DatasetRun.project_id == project_id).order_by(
                DatasetRun.started_at.desc(), DatasetRun.number.desc()
            )
        )
        return [_run_view(row) for row in rows]

    def get(self, project_id: uuid.UUID, code: str) -> RunView:
        number = _number_of(code)
        row = (
            number
            and self._session.execute(
                _VIEW.where(
                    DatasetRun.project_id == project_id, DatasetRun.number == number
                )
            ).one_or_none()
        )
        if not row:
            # Same answer for "missing" and "in another project".
            raise NotFoundError("run_not_found", "This validation run does not exist.")
        return _run_view(row)

    def results(self, project_id: uuid.UUID, code: str) -> ResultsView:
        view = self.get(project_id, code)
        rows = self._session.execute(
            select(RunFinding, DocumentRequirement, FindingReview.status)
            .outerjoin(
                DocumentRequirement, DocumentRequirement.id == RunFinding.requirement_id
            )
            .outerjoin(FindingReview, FindingReview.finding_id == RunFinding.id)
            .where(RunFinding.run_id == view.run.id)
            .order_by(RunFinding.position)
        )
        return ResultsView(
            view,
            [
                FindingView(
                    f"{run_code(view.run.number)}-F{finding.position:02d}",
                    finding,
                    requirement,
                    review or FindingReviewStatus.NOT_REVIEWED,
                )
                for finding, requirement, review in rows
            ],
        )

    def affected_rows(
        self, project_id: uuid.UUID, finding_code: str
    ) -> tuple[Sequence[str], Sequence[tuple[int, DataRow]]]:
        """The columns, and the first affected rows with their numbers in the file.

        The finding itself has the numbers of all of them.
        """
        view, finding = self._finding(project_id, finding_code)
        version = self._versions.get_read(project_id, view.dataset.id, view.version)
        columns = [column.name for column in version.profile.columns]
        if not finding.rows:
            return columns, []
        shown = sorted(finding.rows)[:MAX_AFFECTED_ROWS]
        return columns, self._versions.numbered_rows(version, shown)

    # Reviewing

    def set_review(
        self,
        project_id: uuid.UUID,
        finding_code: str,
        status: FindingReviewStatus,
        *,
        user_id: str,
    ) -> ResultsView:
        """Record what the researcher thinks. The finding itself stays as it is."""
        view, finding = self._finding(project_id, finding_code)
        with self._saving():
            self._session.merge(
                FindingReview(
                    finding_id=finding.id,
                    status=status,
                    reviewed_by=user_id,
                    reviewed_at=utc_now(),
                )
            )
        return self.results(project_id, run_code(view.run.number))

    def _finding(self, project_id: uuid.UUID, code: str) -> tuple[RunView, RunFinding]:
        run, _, position = code.rpartition("-F")
        finding = None
        if re.fullmatch(r"\d{2,9}", position, re.ASCII):
            try:
                view = self.get(project_id, run)
            except NotFoundError:
                view = None
            finding = view and self._session.scalar(
                select(RunFinding).where(
                    RunFinding.run_id == view.run.id,
                    RunFinding.position == int(position),
                )
            )
        if not finding or code != f"{run}-F{finding.position:02d}":
            raise NotFoundError("finding_not_found", "This finding does not exist.")
        return view, finding

    # Running, in a background job

    def process(self, run_id: uuid.UUID) -> None:
        """Run the checks one after another. Findings are saved at the end, all or none.

        It can be repeated: a run that was interrupted has no findings yet.
        """
        run = self._session.get(DatasetRun, run_id)
        if run is None or run.status not in _ACTIVE:
            return
        names = [item["check"] for item in run.checks]
        if not self._save_progress(run_id, names, {}):
            return
        view = self._version_of(run)
        table = self._read(view)
        requirements = self._requirements_of(run.document_id)
        data = _checked_data(run, table, requirements)
        passages = self._passages(run, names)

        done: dict[str, Sequence[RunFinding]] = {}
        for name in names:
            done[name] = [
                _to_record(run_id, name, found, requirement, table, data, passages)
                for found, requirement in _run_check(name, table, data, requirements)
            ]
            if len(done) < len(names) and not self._save_progress(run_id, names, done):
                return  # another server has finished it meanwhile
        self._complete(run, names, done)

    def _complete(
        self,
        run: DatasetRun,
        names: Sequence[str],
        done: Mapping[str, Sequence[RunFinding]],
    ) -> None:
        findings = [finding for name in names for finding in done[name]]
        counts = Counter(finding.severity for finding in findings)
        now = utc_now()
        with self._saving():
            if not self._update(
                run.id,
                status=RunStatus.COMPLETED,
                checks=_progress(names, done),
                completed_at=now,
                **{
                    f"{severity.value}_count": counts[severity] for severity in Severity
                },
            ):
                return
            for position, finding in enumerate(findings, start=1):
                finding.position = position
                self._session.add(finding)
            self._record(ActivityType.VALIDATION_COMPLETED, run, now)
        logger.info("Validation run completed id=%s findings=%d", run.id, len(findings))

    def mark_failed(self, run_id: uuid.UUID, reason: str) -> None:
        """Without committing."""
        run = self._session.get(DatasetRun, run_id)
        if run is None or run.status not in _ACTIVE:
            return
        now = utc_now()
        names = [item["check"] for item in run.checks]
        if self._update(
            run_id,
            status=RunStatus.FAILED,
            failure_reason=reason,
            checks=[_check_state(name, "not_completed") for name in names],
            completed_at=now,
        ):
            self._record(ActivityType.VALIDATION_FAILED, run, now)

    def _save_progress(
        self,
        run_id: uuid.UUID,
        names: Sequence[str],
        done: Mapping[str, Sequence[RunFinding]],
    ) -> bool:
        with self._saving():
            return self._update(
                run_id,
                status=RunStatus.RUNNING,
                checks=_progress(names, done, is_running=True),
            )

    def _update(self, run_id: uuid.UUID, **values) -> bool:
        """Change a run that has not finished. Return False if it has."""
        changed = self._session.execute(
            update(DatasetRun)
            .where(DatasetRun.id == run_id, DatasetRun.status.in_(_ACTIVE))
            .values(**values)
            .execution_options(synchronize_session=False)
        )
        return changed.rowcount == 1

    def _record(self, type: ActivityType, run: DatasetRun, at) -> None:
        record_activity(
            self._session,
            run.project_id,
            type,
            subject=run_code(run.number),
            user_id=run.started_by,
            occurred_at=at,
        )

    def _version_of(self, run: DatasetRun) -> VersionView:
        version = self._session.get_one(DatasetVersion, run.version_id)
        return self._versions.get_read(
            run.project_id, version.dataset_id, version.version
        )

    def _read(self, view: VersionView) -> CheckedTable:
        names = [column.name for column in view.profile.columns]
        with self._versions.prepared_rows(view) as rows:
            return read_table(Table(None, names, rows.all(), fixed_width=False), names)

    def _passages(
        self, run: DatasetRun, names: Collection[str]
    ) -> Sequence[PassageView]:
        if not _WITH_CONTEXT & set(names):
            return []
        research_set = self._research_sets.get(run.version_id)
        return research_set.passages if research_set else []

    # Helpers

    def _requirements(
        self, chosen: MethodologyRef | None
    ) -> Sequence[DocumentRequirement]:
        return self._requirements_of(chosen and chosen.document_id)

    def _requirements_of(
        self, document_id: uuid.UUID | None
    ) -> Sequence[DocumentRequirement]:
        """Only what a researcher confirmed. The document is verified, so it can't change."""
        if document_id is None:
            return []
        return self._session.scalars(
            select(DocumentRequirement)
            .where(
                DocumentRequirement.document_id == document_id,
                DocumentRequirement.decision == RequirementDecision.CONFIRMED,
            )
            .order_by(DocumentRequirement.position)
        ).all()

    def _saving(self):
        return transaction(
            self._session, "edit_conflict", "Something changed meanwhile. Try again."
        )


def _why_no_methodology(choice: MethodologyChoice) -> str | None:
    if choice.methodology is None:
        return "No verified methodology applies to this experiment."
    if count := len(choice.undecided):
        return (
            "1 column mapping still needs your decision."
            if count == 1
            else f"{count} column mappings still need your decision."
        )
    if not choice.confirmed:
        return "Map at least one column to the methodology first."
    return None


def _progress(
    names: Iterable[str],
    done: Mapping[str, Sequence[RunFinding]],
    *,
    is_running: bool = False,
) -> list[dict]:
    states = []
    for name in names:
        if name in done:
            counts = Counter(finding.severity.value for finding in done[name])
            states.append(_check_state(name, "completed", dict(counts)))
        else:
            states.append(_check_state(name, "running" if is_running else "waiting"))
            is_running = False
    return states


def _check_state(name: str, status: str, counts: dict[str, int] | None = None) -> dict:
    if counts is not None:
        counts = {
            severity.value: counts.get(severity.value, 0) for severity in Severity
        }
    return {"check": name, "status": status, "counts": counts}


def _checked_data(
    run: DatasetRun, table: CheckedTable, requirements: Sequence[DocumentRequirement]
) -> CheckedData:
    columns = {column.name: column for column in table.columns}
    return CheckedData(
        table,
        {item["variable"]: columns[item["column"]] for item in run.mappings},
        tuple(map(_to_requirement, requirements)),
    )


def _to_requirement(record: DocumentRequirement) -> Requirement:
    return Requirement(record.kind, record.statement, record.interpretation)


def _run_check(
    name: str,
    table: CheckedTable,
    data: CheckedData,
    requirements: Sequence[DocumentRequirement],
) -> Iterable[tuple[Found, DocumentRequirement | None]]:
    if is_general(name):
        for found in general.run_check(name, table):
            yield found, None
        return
    for requirement in requirements:
        if requirement.kind.value == name:
            for found in methodology.check_requirement(
                _to_requirement(requirement), data
            ):
                yield found, requirement


def _to_record(
    run_id: uuid.UUID,
    name: str,
    found: Found,
    requirement: DocumentRequirement | None,
    table: CheckedTable,
    data: CheckedData,
    passages: Sequence[PassageView],
) -> RunFinding:
    evidence = [
        {"label": label, "value": value} for label, value in found.evidence.items()
    ]
    if name in _WITH_CONTEXT and found.severity is not Severity.INFORMATION:
        variables = [
            v for v, column in data.columns.items() if column.name == found.column
        ]
        if related := _related(found.column, variables, passages):
            evidence.append({"label": RELATED_RESEARCH, "value": related})
    return RunFinding(
        id=uuid.uuid4(),
        run_id=run_id,
        check_name=name,
        severity=found.severity,
        title=found.title,
        description=found.description,
        rule=methodology.RULE if requirement else general.RULES[name],
        column_name=found.column,
        rows=[table.numbers[index] for index in found.rows],
        evidence=evidence,
        requirement_id=requirement and requirement.id,
    )


def _related(
    column: str | None, variables: Sequence[str], passages: Sequence[PassageView]
) -> str:
    """Where the Research Set mentions this column. It never changes a finding."""
    terms = search_terms([column, *variables]) if column else {}
    places = [
        f"{view.file.original_filename} v{view.file.version}, {view.passage.source}"
        for view in passages
        if terms.keys() & set(view.passage.matched_terms)
    ]
    return "; ".join(list(dict.fromkeys(places))[:_MAX_PASSAGES])


def _number_of(code: str) -> int | None:
    match = re.fullmatch(r"VR-(\d{4,9})", code, re.ASCII)
    return int(match[1]) if match and run_code(int(match[1])) == code else None


def _run_view(row) -> RunView:
    run, project_name, dataset, version, experiment_name, document, file = row
    return RunView(
        run,
        project_name,
        dataset,
        version,
        experiment_name,
        document
        and MethodologyRef(
            document_id=document.id,
            filename=file.original_filename,
            version=file.version,
            verified=document.verified is True,
        ),
    )


_VIEW = (
    select(
        DatasetRun,
        Project.name,
        NamedDataset,
        DatasetVersion.version,
        Experiment.name,
        Document,
        ProjectFile,
    )
    .join(Project, Project.id == DatasetRun.project_id)
    .join(DatasetVersion, DatasetVersion.id == DatasetRun.version_id)
    .join(NamedDataset, NamedDataset.id == DatasetVersion.dataset_id)
    .join(Experiment, Experiment.id == NamedDataset.experiment_id)
    .outerjoin(Document, Document.id == DatasetRun.document_id)
    .outerjoin(ProjectFile, ProjectFile.id == Document.file_id)
)


def register_run_jobs(
    jobs: JobQueue, storage: OriginalStorage, settings: Settings
) -> None:
    def service(session: Session) -> DatasetRunService:
        versions = DatasetVersionService(session, storage, settings, jobs)
        mappings = VariableMappingService(session, versions)
        research_sets = ResearchSetService(session, versions, mappings)
        usage = UsageLimits(session, settings)
        return DatasetRunService(
            session, versions, mappings, research_sets, jobs, usage
        )

    def run(session: Session, payload: dict) -> None:
        service(session).process(uuid.UUID(payload["run_id"]))

    def on_failure(session: Session, payload: dict, failure: JobFailure) -> None:
        service(session).mark_failed(uuid.UUID(payload["run_id"]), failure.message)

    jobs.register(VALIDATE_DATASET, JobKind(run, on_failure))
