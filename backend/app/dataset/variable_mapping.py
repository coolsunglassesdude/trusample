"""Links the columns of a dataset version to the variables a methodology requires.

Only researchers' decisions are stored. Suggestions are worked out again whenever they are
shown, and count for nothing until a researcher confirms them.

``mapping.py`` does this for the first endpoints, whose methodologies are other records.
"""

import logging
import re
import uuid
from collections import defaultdict
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.database.models import (
    DatasetMapping,
    DatasetRun,
    DatasetVersion,
    Document,
    DocumentCategory,
    DocumentRequirement,
    DocumentStatus,
    ProjectFile,
    RequirementDecision,
    RequirementType,
    utc_now,
)
from app.dataset.names import to_words
from app.dataset.versions import DatasetVersionService, VersionView
from app.documents.statements import list_variables
from app.project_brain.errors import InvalidError
from app.workspace.service import MethodologyRef

# Log IDs only: names may be sensitive research information.
logger = logging.getLogger(__name__)

# Sharing one of these says nothing about what a column holds.
SMALL_WORDS = frozenset(
    "a an and are as at be by for from in is it no not of on or per so the to we with"
    .split()
)


@dataclass(frozen=True)
class ColumnLink:
    column: str
    variable: str | None
    status: str  # "confirmed", "suggested", "needs_review" or "unmapped"


@dataclass(frozen=True)
class MethodologyChoice:
    """The methodologies that apply to a version, and the columns read with one of them."""

    methodologies: list[MethodologyRef]
    methodology: MethodologyRef | None
    unverified: MethodologyRef | None
    variables: list[str]
    links: list[ColumnLink]

    @property
    def confirmed(self) -> list[ColumnLink]:
        return [link for link in self.links if link.status == "confirmed"]

    @property
    def undecided(self) -> list[ColumnLink]:
        return [link for link in self.links if link.status in ("suggested", "needs_review")]


@dataclass(frozen=True)
class _Option:
    methodology: MethodologyRef
    variables: list[str]
    links: list[ColumnLink]
    last_used: datetime | None


class VariableMappingService:
    """Callers must already have checked access to the project."""

    def __init__(self, session: Session, versions: DatasetVersionService):
        self._session = session
        self._versions = versions

    def choose(
        self,
        view: VersionView,
        columns: Sequence[str],
        methodology_id: uuid.UUID | None,
        *,
        strict: bool = False,
    ) -> MethodologyChoice:
        """Without a request, prefer the methodology used last, then the closest match.

        "Used" means that columns of this version were decided with it, or else that the
        dataset's latest methodology run was made with it.

        ``strict`` refuses a methodology that does not apply, instead of taking another.
        """
        documents = self._documents(view)
        options = [
            self._option(view, columns, methodology)
            for methodology, _ in documents
            if methodology.verified
        ]
        requested = [o for o in options if o.methodology.document_id == methodology_id]
        if strict and methodology_id and not requested:
            raise InvalidError(
                "methodology_not_applicable",
                "This methodology does not apply to this dataset.",
            )
        used = [option for option in options if option.last_used]
        if requested:
            chosen = requested[0]
        elif used:
            chosen = max(used, key=lambda option: option.last_used)
        else:  # the newest of those that match equally well
            run_with = self._last_run_with(view) if options else None
            chosen = next(
                (o for o in options if o.methodology.document_id == run_with), None
            ) or max(options, key=_matches, default=None)
        return MethodologyChoice(
            methodologies=[option.methodology for option in options],
            methodology=chosen and chosen.methodology,
            unverified=next(
                (ref for ref, status in documents if status is DocumentStatus.NEEDS_REVIEW),
                None,
            ),
            variables=chosen.variables if chosen else [],
            links=chosen.links if chosen else link_columns(columns, [], {}),
        )

    def set(
        self,
        project_id: uuid.UUID,
        dataset_id: uuid.UUID,
        version: int,
        *,
        methodology_id: uuid.UUID | None,
        column: str,
        variable: str | None,
        user_id: str,
    ) -> None:
        """Record a decision. Without a variable, the column is left unmapped."""
        view = self._versions.get_read(project_id, dataset_id, version)
        with self._versions.preparing(view):
            columns = _columns(view)
            choice = self.choose(view, columns, methodology_id, strict=True)
            if choice.methodology is None or column not in columns:
                raise InvalidError(
                    "column_not_mappable", "This column cannot be mapped."
                )
            if variable and variable not in choice.variables:
                raise InvalidError(
                    "variable_not_found",
                    "The methodology does not name this variable.",
                )
            owner = next(
                (link.column for link in choice.confirmed if link.variable == variable),
                column,
            )
            if owner != column:
                raise InvalidError(
                    "variable_taken", f"{variable} is already mapped to {owner}."
                )
            self._save(view, choice.methodology, {column: variable or None}, user_id)

    def confirm_suggested(
        self,
        project_id: uuid.UUID,
        dataset_id: uuid.UUID,
        version: int,
        *,
        methodology_id: uuid.UUID | None,
        user_id: str,
    ) -> None:
        """Confirm every exact match. Uncertain ones are left for the researcher."""
        view = self._versions.get_read(project_id, dataset_id, version)
        with self._versions.preparing(view):
            choice = self.choose(view, _columns(view), methodology_id, strict=True)
            suggested = {
                link.column: link.variable
                for link in choice.links
                if link.status == "suggested"
            }
            if not suggested:
                raise InvalidError(
                    "nothing_suggested", "There are no suggested mappings to confirm."
                )
            self._save(view, choice.methodology, suggested, user_id)

    def _save(
        self,
        view: VersionView,
        methodology: MethodologyRef,
        decisions: Mapping[str, str | None],
        user_id: str,
    ) -> None:
        """Save each decision that is new, with a line in the Transformation Log."""
        now = utc_now()
        saved = {m.column_position: m for m in self._decisions(view, methodology)}
        descriptions = []
        for position, column in enumerate(_columns(view), start=1):
            if column not in decisions:
                continue
            variable = decisions[column]
            mapping = saved.get(position)
            if mapping and mapping.variable == variable:
                continue  # such as a request that was sent twice
            if mapping is None:
                mapping = DatasetMapping(
                    version_id=view.version.id,
                    document_id=methodology.document_id,
                    column_position=position,
                )
                self._session.add(mapping)
            mapping.variable = variable
            mapping.decided_by = user_id
            mapping.decided_at = now
            descriptions.append(
                f"Confirmed that {column} is {variable}"
                if variable
                else f"Left {column} unmapped"
            )
        self._versions.log(view, descriptions, user_id=user_id, at=now)
        logger.info(
            "Columns decided version=%s methodology=%s count=%d",
            view.version.id, methodology.document_id, len(descriptions),
        )

    def _option(
        self, view: VersionView, columns: Sequence[str], methodology: MethodologyRef
    ) -> _Option:
        decisions = self._decisions(view, methodology)
        variables = self._variables(methodology.document_id)
        decided = {
            columns[decision.column_position - 1]: decision.variable
            for decision in decisions
            if columns  # there are none if the original can't be read any more
        }
        return _Option(
            methodology,
            variables,
            link_columns(columns, variables, decided),
            max((decision.decided_at for decision in decisions), default=None),
        )

    def _last_run_with(self, view: VersionView) -> uuid.UUID | None:
        """The methodology of the latest run of any version that used one."""
        return self._session.scalar(
            select(DatasetRun.document_id)
            .join(DatasetVersion, DatasetVersion.id == DatasetRun.version_id)
            .where(
                DatasetVersion.dataset_id == view.dataset.id,
                DatasetRun.document_id.is_not(None),
            )
            .order_by(DatasetRun.number.desc())
            .limit(1)
        )

    def _decisions(
        self, view: VersionView, methodology: MethodologyRef
    ) -> Sequence[DatasetMapping]:
        return self._session.scalars(
            select(DatasetMapping).where(
                DatasetMapping.version_id == view.version.id,
                DatasetMapping.document_id == methodology.document_id,
            )
        ).all()

    def _documents(
        self, view: VersionView
    ) -> list[tuple[MethodologyRef, DocumentStatus]]:
        """Methodology for the dataset's experiment or the whole project, newest first."""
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
        """These can't change, because a verified document can't."""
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


def link_columns(
    columns: Sequence[str], variables: Sequence[str], decided: Mapping[str, str | None]
) -> list[ColumnLink]:
    """The researcher's decisions, and a proposal for each other column if there is one.

    The same words are suggested, and sharing some words needs review. Nothing is picked
    when names fit equally well. Several columns that fit one variable all need review. A
    column that fits several variables gets no proposal, because it can show only one.
    """
    taken = set(decided.values())
    column_words = {c: _column_words(c, columns) for c in columns if c not in decided}
    variable_words = {v: to_words(v) for v in variables if v not in taken}
    by_score: dict[float, list[tuple[str, str]]] = defaultdict(list)
    for column, words in column_words.items():
        for variable, others in variable_words.items():
            if score := _score(words, others):
                by_score[score].append((column, variable))

    proposals: dict[str, tuple[str, str]] = {}
    settled: set[str] = set()  # columns
    for score in sorted(by_score, reverse=True):
        fits: dict[str, list[str]] = defaultdict(list)
        for column, variable in by_score[score]:
            if column not in settled and variable not in taken:
                fits[column].append(variable)
        settled |= fits.keys()
        rivals: dict[str, list[str]] = defaultdict(list)
        for column, found in fits.items():
            if len(found) == 1:
                rivals[found[0]].append(column)
        for variable, found in rivals.items():
            taken.add(variable)
            is_exact = score == _EXACT and len(found) == 1
            for column in found:
                proposals[column] = variable, "suggested" if is_exact else "needs_review"

    links = []
    for column in columns:
        if variable := decided.get(column):
            links.append(ColumnLink(column, variable, "confirmed"))
        else:
            links.append(ColumnLink(column, *proposals.get(column, (None, "unmapped"))))
    return links


_EXACT = float("inf")


def _column_words(column: str, columns: Sequence[str]) -> tuple[str, ...]:
    """"Yield (2)" is how a second column named "Yield" is shown, so they are rivals."""
    repeated = re.fullmatch(r"(.+) \(\d+\)", column, re.DOTALL)
    return to_words(repeated[1] if repeated and repeated[1] in columns else column)


def _score(first: tuple[str, ...], second: tuple[str, ...]) -> float:
    """How many words are shared. 0 means unrelated."""
    if first and first == second:
        return _EXACT
    shared = set(first) & set(second)
    return sum(1 for word in shared if is_telling(word))


def is_telling(word: str) -> bool:
    return word not in SMALL_WORDS and bool(re.search(r"[^\W\d_]", word))


def _matches(option: _Option) -> int:
    return sum(link.variable is not None for link in option.links)


def _columns(view: VersionView) -> list[str]:
    return [column.name for column in view.profile.columns]
