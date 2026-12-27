"""Finds passages in a project's research context that relate to a dataset version.

They are background for explanations, and never a validation rule. The search only compares
words, so the same documents always give the same passages. Nothing is sent to Claude.
"""

import heapq
import logging
import math
import re
import uuid
from collections import Counter
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import datetime

from sqlalchemy import delete, func, or_, select
from sqlalchemy.orm import Session

from app.database.models import (
    Document,
    DocumentCategory,
    DocumentPassage,
    DocumentStatus,
    ProjectFile,
    ResearchPassage,
    ResearchSet,
    utc_now,
)
from app.dataset.names import to_words
from app.dataset.variable_mapping import (
    SMALL_WORDS,
    VariableMappingService,
    is_telling,
)
from app.dataset.versions import DatasetVersionService, VersionView
from app.documents.suggestions import describe_source

# Log IDs only: names and passages may be sensitive research information.
logger = logging.getLogger(__name__)

MAX_PASSAGES = 20

# Common in column names, but on their own they say nothing about the subject.
_GENERIC = frozenset(
    "id code index key number no num nr name label type value values unit units data date "
    "time datetime timestamp day days week weeks month months year years hour hours minute "
    "minutes second seconds start end first last sample samples group groups rep reps "
    "replicate replicates note notes comment comments remark remarks status result results "
    "measurement measured total sum count mean average avg min max minimum maximum std sd "
    "se error column row".split()
)
_TOKEN = re.compile(r"[^\W_]+")


@dataclass(frozen=True)
class PassageView:
    passage: ResearchPassage
    document: Document
    file: ProjectFile


@dataclass(frozen=True)
class ResearchSetView:
    prepared_at: datetime
    passages: Sequence[PassageView]


@dataclass(frozen=True)
class Match:
    passage: DocumentPassage
    terms: list[str]
    relevance: float


class ResearchSetService:
    """Callers must already have checked access to the project."""

    def __init__(
        self,
        session: Session,
        versions: DatasetVersionService,
        mappings: VariableMappingService,
    ):
        self._session = session
        self._versions = versions
        self._mappings = mappings

    def get(self, version_id: uuid.UUID) -> ResearchSetView | None:
        found = self._session.get(ResearchSet, version_id)
        if found is None:
            return None
        rows = self._session.execute(
            select(ResearchPassage, Document, ProjectFile)
            .join(Document, Document.id == ResearchPassage.document_id)
            .join(ProjectFile, ProjectFile.id == Document.file_id)
            .where(ResearchPassage.version_id == version_id)
            .order_by(ResearchPassage.position)
        )
        return ResearchSetView(found.prepared_at, [PassageView(*row) for row in rows])

    def prepare(
        self,
        project_id: uuid.UUID,
        dataset_id: uuid.UUID,
        version: int,
        *,
        methodology_id: uuid.UUID | None,
        user_id: str,
    ) -> None:
        """Search again, and replace what was found before."""
        view = self._versions.get_read(project_id, dataset_id, version)
        columns = [column.name for column in view.profile.columns]
        choice = self._mappings.choose(view, columns, methodology_id, strict=True)
        # A column called "GY" only finds something through its confirmed variable.
        names = columns + [link.variable for link in choice.confirmed]
        documents = self._documents(view)
        matches = find_passages(names, self._passages(documents))
        with self._versions.preparing(view):
            now = utc_now()
            version_id = view.version.id
            for table in (ResearchPassage, ResearchSet):
                self._session.execute(
                    delete(table)
                    .where(table.version_id == version_id)
                    .execution_options(synchronize_session=False)
                )
            self._session.add(
                ResearchSet(version_id=version_id, prepared_by=user_id, prepared_at=now)
            )
            self._session.flush()  # the passages refer to it
            for position, match in enumerate(matches, start=1):
                self._session.add(
                    ResearchPassage(
                        version_id=version_id,
                        position=position,
                        document_id=documents[match.passage.file_id],
                        source=describe_source(match.passage.page, match.passage.section),
                        text=match.passage.text.strip(),
                        matched_terms=match.terms,
                        relevance=match.relevance,
                    )
                )
            self._versions.log(
                view, ["Prepared the Research Set"], user_id=user_id, at=now
            )
        logger.info(
            "Research Set prepared version=%s documents=%d passages=%d",
            version_id, len(documents), len(matches),
        )

    def _documents(self, view: VersionView) -> dict[uuid.UUID, uuid.UUID]:
        """The newest version of each document that applies: its ID by its file's ID."""
        rows = self._session.execute(
            select(Document.file_id, Document.id)
            .add_columns(
                func.row_number()
                .over(
                    partition_by=ProjectFile.lineage_key,
                    order_by=ProjectFile.version.desc(),
                )
                .label("age")
            )
            .join(ProjectFile, ProjectFile.id == Document.file_id)
            .where(
                Document.project_id == view.dataset.project_id,
                Document.category == DocumentCategory.RESEARCH_CONTEXT,
                Document.status == DocumentStatus.PROCESSED,
                or_(
                    Document.experiment_id.is_(None),
                    Document.experiment_id == view.dataset.experiment_id,
                ),
            )
            .order_by(ProjectFile.uploaded_at.desc(), Document.id)
        )
        return {file_id: document_id for file_id, document_id, age in rows if age == 1}

    def _passages(self, file_ids: Iterable[uuid.UUID]) -> Iterable[DocumentPassage]:
        for file_id in file_ids:
            yield from self._session.scalars(
                select(DocumentPassage)
                .where(DocumentPassage.file_id == file_id)
                .order_by(DocumentPassage.position)
            )


def find_passages(
    names: Iterable[str], passages: Iterable[DocumentPassage]
) -> list[Match]:
    """The most relevant passages that mention something the names say, best first.

    A whole name such as "grain yield" counts, and so does each of its words that is not
    too general. Rare terms count more than common ones.
    """
    terms = search_terms(names)
    total = 0
    counts: Counter[str] = Counter()
    found: list[tuple[DocumentPassage, list[str]]] = []
    for passage in passages:
        total += 1
        text = f" {' '.join(_tokens(passage.text))} "
        words = set(text.split())
        matched = [
            term
            for term, parts in terms.items()
            if parts[0] in words and f" {' '.join(parts)} " in text
        ]
        if matched:
            counts.update(matched)
            found.append((passage, matched))

    scored = []
    for passage, matched in found:
        weights = {term: math.log(1 + total / counts[term]) for term in matched}
        # "grain" and "yield" add nothing where "grain yield" was found.
        covered = {part for t in matched if len(terms[t]) > 1 for part in terms[t]}
        own = [t for t in matched if len(terms[t]) > 1 or terms[t][0] not in covered]
        own.sort(key=lambda term: -weights[term])
        scored.append((sum(weights[term] for term in own), passage, own))
    best = heapq.nlargest(MAX_PASSAGES, scored, key=lambda item: item[0])
    # Between 0 and 1, and higher for a higher score. Not a probability.
    return [Match(p, own, round(score / (score + 2), 2)) for score, p, own in best]


def search_terms(names: Iterable[str]) -> dict[str, tuple[str, ...]]:
    """What to search for, as it is shown and as it is compared."""
    terms: dict[str, tuple[str, ...]] = {}
    known: set[tuple[str, ...]] = set()
    for name in names:
        words = [word for word in to_words(name) if re.search(r"[^\W\d_]", word)]
        singles = [
            [word]
            for word in words
            # Short words only count as a whole name, such as "pH".
            if is_telling(word)
            and word not in _GENERIC
            and (len(word) > 3 or len(words) == 1 and len(word) > 1)
        ]
        # "Sample ID" is as general as its words are.
        if len(words) > 1 and any(w not in _GENERIC | SMALL_WORDS for w in words):
            singles.insert(0, words)
        for found in singles:
            parts = tuple(_tokens(" ".join(found)))
            if parts and parts not in known:
                known.add(parts)
                terms[" ".join(found)] = parts
    return terms


def _tokens(text: str) -> list[str]:
    return [_singular(word) for word in _TOKEN.findall(text.casefold())]


def _singular(word: str) -> str:
    """Enough to find "yields" for "yield". Both sides are treated the same."""
    if len(word) > 3 and word.endswith("s") and not word.endswith(("ss", "us", "is")):
        return word[:-3] + "y" if word.endswith("ies") else word[:-1]
    return word
