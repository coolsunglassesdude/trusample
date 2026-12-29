"""Collects what Claude is given: issues, verified methodology and research notes.

The raw dataset is never sent, only the issues with their first few affected values.
File names and user IDs are left out as well.
"""

import re
import uuid
from collections.abc import Iterable, Iterator, Sequence
from dataclasses import dataclass

from sqlalchemy.orm import Session

from app.database.brain_repositories import ExperimentRepository, ResearchRepository
from app.database.models import ProjectFile, ResearchItem
from app.database.repositories import FileRepository, ProjectRepository
from app.explanation.prompt import INSTRUCTIONS
from app.explanation.request_size import MAX_REQUEST_CHARACTERS, Space, to_json
from app.ingestion.passages import Block, build_passages
from app.issues.consolidation import ConsolidatedIssue
from app.issues.service import IssueReport
from app.project_brain.methodology import (
    MethodologyService,
    RequirementView,
    VersionRef,
)

_MAX_ROWS = 20
_MAX_RESEARCH_ITEMS = 50
_MAX_RESEARCH_CHARACTERS = 20_000
_METHODOLOGY = "verified_methodology"
_RESEARCH = "background_research"
_WORD = re.compile(r"[^\W\d_]{4,}")


@dataclass(frozen=True)
class Context:
    content: str  # the JSON sent to Claude
    # By the short ID that Claude uses: where each requirement or excerpt came from.
    sources: dict[str, dict]

    @property
    def is_too_long(self) -> bool:
        """Even without anything that can be left out, so with fewer issues it may fit."""
        return len(INSTRUCTIONS) + len(self.content) > MAX_REQUEST_CHARACTERS


@dataclass(frozen=True)
class _Excerpt:
    item: ResearchItem
    file: ProjectFile | None
    text: str
    page: int | None
    section: str | None


class ContextBuilder:
    def __init__(self, session: Session):
        self._projects = ProjectRepository(session)
        self._experiments = ExperimentRepository(session)
        self._methodology = MethodologyService(session)
        self._research = ResearchRepository(session)
        self._files = FileRepository(session)

    def build(
        self, report: IssueReport, issues: Sequence[ConsolidatedIssue]
    ) -> Context:
        dataset = report.dataset.dataset
        requirements: list[RequirementView] = []
        if report.run.methodology_version is not None:
            # The version that this run used, even if a newer one is active now.
            requirements = self._methodology.get_verified_version(
                VersionRef(
                    dataset.project_id,
                    dataset.experiment_id,
                    report.run.methodology_version,
                )
            ).requirements
        names = {
            view.requirement.id: f"R{number}"
            for number, view in enumerate(requirements, start=1)
        }
        excerpts = self._excerpts(
            dataset.project_id, dataset.experiment_id, _search_words(report, issues)
        )

        project = self._projects.get(dataset.project_id)
        experiment = self._experiments.get(dataset.project_id, dataset.experiment_id)
        content = {
            "study": {"project": project.name, "experiment": experiment.name},
            _METHODOLOGY: [],
            _RESEARCH: [],
            "incomplete": [_METHODOLOGY, _RESEARCH],
            "issues": [_describe(issue, names) for issue in issues],
        }
        space = Space(INSTRUCTIONS, content)

        # In the order of their importance: whatever comes last is left out first.
        cited = {issue["requirement_id"] for issue in content["issues"]}
        described = {
            names[view.requirement.id]: {
                "id": names[view.requirement.id],
                "kind": view.requirement.kind.value,
                "value": view.requirement.value,
                "page": view.requirement.source_page,
                "section": view.requirement.source_section,
                "quote": view.requirement.source_quote,
            }
            for view in requirements
        }
        chosen = {n for n in described if n in cited and space.take(described[n])}
        sources = {}
        for number, excerpt in enumerate(excerpts, start=1):
            item = {
                "id": f"B{number}",
                "kind": excerpt.item.kind.value,
                "title": excerpt.item.title,
                "section": excerpt.section,
                "text": excerpt.text,
            }
            if space.take(item):
                content[_RESEARCH].append(item)
                sources[item["id"]] = _research_source(excerpt)
        chosen |= {n for n in described if n not in cited and space.take(described[n])}
        content[_METHODOLOGY] = [r for name, r in described.items() if name in chosen]
        sources |= {
            names[view.requirement.id]: _requirement_source(view)
            for view in requirements
            if names[view.requirement.id] in chosen
        }
        content["incomplete"] = [
            part
            for part, count in ((_METHODOLOGY, len(described)), (_RESEARCH, len(excerpts)))
            if len(content[part]) < count
        ]
        return Context(to_json(content), sources)

    def _excerpts(
        self, project_id: uuid.UUID, experiment_id: uuid.UUID, words: set[str]
    ) -> list[_Excerpt]:
        """Research about this experiment or the whole project, best matches first.

        Written notes are short and may matter without sharing a word with an issue.
        Documents are long, so only passages that mention something relevant count.
        """
        ranked = []
        items = self._research.for_experiment(
            project_id, experiment_id, limit=_MAX_RESEARCH_ITEMS
        )
        for item in items:
            for excerpt in self._read(item):
                matches = len(words & _words(excerpt.text))
                if matches or item.file_id is None:
                    ranked.append((matches, excerpt))
        ranked.sort(key=lambda pair: -pair[0])  # stable: otherwise newest first

        chosen, space = [], _MAX_RESEARCH_CHARACTERS
        for _, excerpt in ranked:
            if len(excerpt.text) <= space:
                chosen.append(excerpt)
                space -= len(excerpt.text)
        return chosen

    def _read(self, item: ResearchItem) -> Iterator[_Excerpt]:
        if item.file_id is None:
            lines = item.content.splitlines(keepends=True)
            for passage in build_passages(Block(line) for line in lines)[0]:
                yield _Excerpt(item, None, passage.text, None, None)
            return
        file = self._files.get(item.project_id, item.file_id)
        for passage in self._files.all_passages(item.file_id):
            yield _Excerpt(item, file, passage.text, passage.page, passage.section)


def _describe(issue: ConsolidatedIssue, names: dict[uuid.UUID, str]) -> dict:
    found = issue.view.issue
    return {
        "issue_id": str(found.id),
        "type": found.issue_type,
        "severity": found.severity.value,
        "found_by": found.source_engine.value,
        "description": found.description,
        "detection_method": found.detection_method,
        "rule": found.rule,
        "requirement_id": names.get(found.requirement_id),
        "column": found.column_name,
        "row_count": found.row_count,
        "rows": found.rows[:_MAX_ROWS],
        "examples": found.examples,
        "evidence": found.evidence,
        "also_reported_as": [d.description for d in issue.duplicates],
    }


def _requirement_source(view: RequirementView) -> dict:
    requirement = view.requirement
    return {
        "kind": "requirement",
        "requirement_id": str(requirement.id),
        "research_item_id": None,
        "title": None,
        **_location(
            view.source_file, requirement.source_page, requirement.source_section
        ),
    }


def _research_source(excerpt: _Excerpt) -> dict:
    return {
        "kind": "research",
        "requirement_id": None,
        "research_item_id": str(excerpt.item.id),
        "title": excerpt.item.title,
        **_location(excerpt.file, excerpt.page, excerpt.section),
    }


def _location(file: ProjectFile | None, page: int | None, section: str | None) -> dict:
    return {
        "file_id": str(file.id) if file else None,
        "file_name": file.original_filename if file else None,
        "file_version": file.version if file else None,
        "page": page,
        "section": section,
    }


def _search_words(report: IssueReport, issues: Iterable[ConsolidatedIssue]) -> set[str]:
    """Words naming what the issues are about: columns, variables and groups."""
    variables = {
        column["position"]: column["variable"]
        for column in report.run.run.column_mapping or []
    }
    texts = []
    for issue in issues:
        found, requirement = issue.view.issue, issue.view.requirement
        texts += [found.column_name, variables.get(found.column_position)]
        if requirement:
            value = requirement.requirement.value
            texts += [value.get(key) for key in ("name", "variable", "group")]
    return _words(" ".join(text for text in texts if text))


def _words(text: str) -> set[str]:
    return {word.casefold() for word in _WORD.findall(text)}
