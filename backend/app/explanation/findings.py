"""Explains the findings of ``app/checks``. ``service.py`` does it for the first endpoints.

Asking Claude is a background job for each group of findings. Every success is saved as a
new version, and nothing here can change a run, a finding or an earlier version.
"""

import logging
import uuid
from collections import Counter
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import datetime
from itertools import zip_longest

from sqlalchemy import exists, func, select, update
from sqlalchemy.orm import Session

from app.activity.log import record_activity
from app.checks.service import (
    RELATED_RESEARCH,
    DatasetRunService,
    FindingView,
    ResultsView,
    RunView,
    is_general,
)
from app.config import Settings
from app.database.models import (
    ActivityType,
    DatasetRun,
    DocumentRequirement,
    ExplanationRequest,
    ExplanationStatus,
    FeedbackRating,
    FindingExplanation,
    Job,
    RequirementDecision,
    RunFinding,
    run_code,
    utc_now,
)
from app.dataset.research_set import (
    PassageView,
    ResearchSetService,
    search_terms,
)
from app.dataset.variable_mapping import VariableMappingService
from app.dataset.versions import DatasetVersionService
from app.explanation.checks import IssueAnswer, find_problem
from app.explanation.client import ClaudeClient, ClaudeError
from app.explanation.consent import Consent, ConsentService
from app.explanation.prompt import RUN_INSTRUCTIONS, RUN_PROMPT_VERSION
from app.explanation.request_size import Space, to_json
from app.ingestion.storage import OriginalStorage
from app.jobs.queue import JobFailure, JobKind, JobQueue
from app.project_brain.errors import ConflictError, InvalidError, NotFoundError
from app.project_brain.transactions import transaction
from app.usage import UsageLimits

# Log IDs, counts and codes only: explanations hold research content.
logger = logging.getLogger(__name__)

EXPLAIN_FINDINGS = "explain_findings"

# One request to Claude, and one job. The researcher sees progress after each.
FINDINGS_PER_REQUEST = 5
_MAX_ROWS = 20
_METHODOLOGY = "verified_methodology"
_RESEARCH = "background_research"
# These would only happen again for the next group.
_STOPS_ALL = {
    "claude_timeout",
    "claude_rate_limited",
    "claude_unavailable",
    "claude_request_rejected",
}
# Claude did no work, so they don't count towards anyone's limit.
_NOT_ANSWERED = _STOPS_ALL - {"claude_timeout"} | {"claude_request_too_long"}
_WITHDRAWN = (
    "The consent to AI explanations was withdrawn, so this finding was not sent to"
    " Anthropic."
)
_INTERRUPTED = (
    "The server stopped while Claude was being asked, so there is no explanation. The"
    " finding was not sent again. Try again."
)


@dataclass(frozen=True)
class ExplainedFinding:
    finding: FindingView
    request: ExplanationRequest | None  # the latest one; None if never requested
    versions: Sequence[FindingExplanation]  # newest first


@dataclass(frozen=True)
class RunExplanationsView:
    results: ResultsView
    findings: list[ExplainedFinding]  # in the order of the results


@dataclass(frozen=True)
class _Draft:
    """One finding, before it is clear how much research fits into the request."""

    issue: dict
    related: "list[tuple[PassageView, list[str]]]"  # the best first, with shared terms


@dataclass(frozen=True)
class _Material:
    """What Claude is told about one finding."""

    issue: dict
    passages: list[dict]  # copies, to be saved with the explanation
    limitations: list[str]
    supplied: str  # an explanation may only use numbers and sources from this
    source_ids: set[str]


class FindingExplanationService:
    """Callers must already have checked access to the project."""

    def __init__(
        self,
        session: Session,
        runs: DatasetRunService,
        research_sets: ResearchSetService,
        jobs: JobQueue,
        claude: ClaudeClient,
        usage: UsageLimits,
        consents: ConsentService,
    ):
        self._session = session
        self._runs = runs
        self._research_sets = research_sets
        self._jobs = jobs
        self._claude = claude
        self._usage = usage
        self._consents = consents

    # Reading

    def get(self, project_id: uuid.UUID, code: str) -> RunExplanationsView:
        """Only reads. Claude is never asked for anything here."""
        results = self._runs.results(project_id, code)
        run_id = results.run.run.id
        requests = {
            request.finding_id: request
            for request in self._of_run(ExplanationRequest, run_id)
        }
        versions: dict[uuid.UUID, list[FindingExplanation]] = {}
        for version in self._of_run(FindingExplanation, run_id):
            versions.setdefault(version.finding_id, []).append(version)
        return RunExplanationsView(
            results,
            [
                ExplainedFinding(
                    view,
                    requests.get(view.finding.id),
                    sorted(versions.get(view.finding.id, []), key=lambda v: -v.version),
                )
                for view in results.findings
            ],
        )

    def _of_run(self, model, run_id: uuid.UUID):
        return self._session.scalars(
            select(model)
            .join(RunFinding, RunFinding.id == model.finding_id)
            .where(RunFinding.run_id == run_id)
            .execution_options(populate_existing=True)
        )

    # Requesting

    def request(
        self,
        project_id: uuid.UUID,
        code: str,
        finding_codes: Iterable[str],
        *,
        user_id: str,
    ) -> tuple[RunExplanationsView, int]:
        """Queue the findings to be explained, also those that already are.

        If this person may not have all of them explained now, only as many as still fit
        are queued. Also returns how many were left out. Refused without consent.
        """
        results = self._runs.results(project_id, code)
        wanted = set(finding_codes)
        ids = [view.finding.id for view in results.findings if view.id in wanted]
        if not ids:
            raise InvalidError("no_findings", "Choose at least one finding to explain.")
        self._require_claude()
        batch_id = uuid.uuid4()
        values = {
            "batch_id": batch_id,
            "status": ExplanationStatus.PENDING,
            "failure_reason": None,
            "requested_by": user_id,
        }
        with self._saving():
            self._consents.require(user_id)
            values["requested_at"] = utc_now()  # the consent is older, see find_since
            fitting = self._usage.take_explanations(user_id, len(ids), batch_id)
            left_out = len(ids) - fitting
            if left_out:
                ids = self._by_need(ids)[:fitting]
            # Written first, so that two requests can't both find them free.
            restarted = set(
                self._session.scalars(
                    update(ExplanationRequest)
                    .where(
                        ExplanationRequest.finding_id.in_(ids),
                        ExplanationRequest.status != ExplanationStatus.PENDING,
                    )
                    .values(**values)
                    .returning(ExplanationRequest.finding_id)
                    .execution_options(synchronize_session=False)
                )
            )
            # Fails if there is one already, so if it is being explained now.
            self._session.add_all(
                ExplanationRequest(finding_id=finding_id, **values)
                for finding_id in ids
                if finding_id not in restarted
            )
            self._add_job(batch_id, 1, user_id)
            record_activity(
                self._session,
                project_id,
                ActivityType.EXPLANATIONS_REQUESTED,
                subject=code,
                user_id=user_id,
            )
        logger.info(
            "Explanations queued batch=%s findings=%d left_out=%d",
            batch_id,
            len(ids),
            left_out,
        )
        return self.get(project_id, code), left_out

    def _by_need(self, ids: Sequence[uuid.UUID]) -> list[uuid.UUID]:
        """Those without an explanation first, then those with the oldest one.

        So asking again later continues with the others. Otherwise in the given order.
        """
        explained = dict(
            self._session.execute(
                select(
                    FindingExplanation.finding_id,
                    func.max(FindingExplanation.generated_at),
                )
                .where(FindingExplanation.finding_id.in_(ids))
                .group_by(FindingExplanation.finding_id)
            ).all()
        )
        new = [finding_id for finding_id in ids if finding_id not in explained]
        return new + sorted(
            (finding_id for finding_id in ids if finding_id in explained),
            key=explained.__getitem__,
        )

    def give_feedback(
        self,
        project_id: uuid.UUID,
        explanation_id: uuid.UUID,
        *,
        rating: FeedbackRating,
        note: str,
        user_id: str,
    ) -> RunExplanationsView:
        """Replaces earlier feedback on the same version."""
        found = self._session.execute(
            select(FindingExplanation, DatasetRun.number)
            .join(RunFinding, RunFinding.id == FindingExplanation.finding_id)
            .join(DatasetRun, DatasetRun.id == RunFinding.run_id)
            .where(
                FindingExplanation.id == explanation_id,
                DatasetRun.project_id == project_id,
            )
        ).one_or_none()
        if found is None:
            raise NotFoundError(
                "explanation_not_found", "This explanation does not exist."
            )
        explanation, number = found
        with self._saving():
            explanation.feedback_rating = rating
            explanation.feedback_note = note
            explanation.feedback_by = user_id
            explanation.feedback_at = utc_now()
        return self.get(project_id, run_code(number))

    # Explaining, in background jobs

    def process(self, batch_id: uuid.UUID, number: int) -> None:
        """Explain one group, and queue the next. ``number`` is 1 for the first group.

        Others get a turn between the groups. Every group is marked before it is sent, so
        if the server stops meanwhile, it fails and is not sent a second time.
        """
        self._require_claude()
        if self._has_next(batch_id, number):
            return  # everything was saved, only the job had not ended
        if self._fail_interrupted(batch_id, number):
            return
        waiting = self._waiting(batch_id)
        if not waiting:
            return
        # A batch is what one person requested.
        user_id, requested_at = self._session.execute(
            select(ExplanationRequest.requested_by, ExplanationRequest.requested_at)
            .where(*_still_waiting(batch_id))
            .limit(1)
        ).one()
        run = self._session.get_one(DatasetRun, waiting[0].run_id)
        results = self._runs.results(run.project_id, run_code(run.number))
        ids = {finding.id for finding in waiting}
        group = [view for view in results.findings if view.finding.id in ids]
        group = group[:FINDINGS_PER_REQUEST]
        shared, materials = self._prepare(results.run, group)

        # As late as possible. It also ends the transaction, so that none is open while
        # Claude answers.
        started = self._start(batch_id, number, group, user_id, requested_at)
        if started is None:
            return
        group, consent = started
        outage = None
        try:
            outcomes = self._ask(shared, [materials[view.id] for view in group], consent)
        except ClaudeError as error:
            outcomes = {view.id: error for view in group}
            if error.code in _STOPS_ALL:
                outage = error
        self._save(batch_id, number, group, materials, outcomes, outage, user_id)

    def _waiting(self, batch_id: uuid.UUID) -> Sequence[RunFinding]:
        return self._session.scalars(
            select(RunFinding)
            .join(ExplanationRequest, ExplanationRequest.finding_id == RunFinding.id)
            .where(*_still_waiting(batch_id))
        ).all()

    def _has_next(self, batch_id: uuid.UUID, number: int) -> bool:
        return self._session.get(Job, _job_id(batch_id, number + 1)) is not None

    def _fail_interrupted(self, batch_id: uuid.UUID, number: int) -> bool:
        """Findings that an earlier attempt marked. Return whether there were any.

        Claude may have got them and done the work, so they are not given back.
        """
        with self._saving():
            user_id = self._session.scalar(
                select(ExplanationRequest.requested_by)
                .where(*_still_waiting(_sent_id(batch_id)))
                .limit(1)
            )
            if user_id is None:
                return False
            count = self._fail(_sent_id(batch_id), _INTERRUPTED)
            self._add_next(batch_id, number, user_id)
        logger.warning("Explanations interrupted batch=%s findings=%d", batch_id, count)
        return True

    def _start(
        self,
        batch_id: uuid.UUID,
        number: int,
        group: Sequence[FindingView],
        user_id: str,
        requested_at: datetime,
    ) -> tuple[list[FindingView], Consent] | None:
        """Mark the findings that are sent now, if there is consent to send them.

        Of several servers with the same job, each finding is marked by one. Those that
        are gone, because the project was deleted, are not sent either.
        """
        with self._saving():
            # It waits for whoever withdraws it at the moment, and the other way round.
            consent = self._consents.find_since(user_id, requested_at)
            if consent is None:
                count = self._fail(batch_id, _WITHDRAWN)
                self._usage.give_back_explanations(batch_id, count)
                logger.info("Explanations stopped batch=%s findings=%d", batch_id, count)
                return None
            is_taken_over = self._has_next(batch_id, number) or self._session.scalar(
                select(exists().where(*_still_waiting(_sent_id(batch_id))))
            )
            if is_taken_over:  # this server was frozen, and another one goes on
                return None
            marked = set(
                self._session.scalars(
                    update(ExplanationRequest)
                    .where(
                        *_still_waiting(batch_id),
                        ExplanationRequest.finding_id.in_(
                            [view.finding.id for view in group]
                        ),
                    )
                    .values(batch_id=_sent_id(batch_id))
                    .returning(ExplanationRequest.finding_id)
                    .execution_options(synchronize_session=False)
                )
            )
        sent = [view for view in group if view.finding.id in marked]
        return (sent, consent) if sent else None

    def _add_job(self, batch_id: uuid.UUID, number: int, user_id: str) -> None:
        self._jobs.add(
            self._session,
            EXPLAIN_FINDINGS,
            {"batch_id": str(batch_id), "group": number},
            user_id=user_id,
            id=_job_id(batch_id, number),
        )

    def _add_next(self, batch_id: uuid.UUID, number: int, user_id: str) -> None:
        """Without committing. Only if something is left, and never twice."""
        is_left = self._session.scalar(
            select(
                exists().where(
                    ExplanationRequest.batch_id.in_((batch_id, _sent_id(batch_id))),
                    ExplanationRequest.status == ExplanationStatus.PENDING,
                )
            )
        )
        if is_left and not self._has_next(batch_id, number):
            self._add_job(batch_id, number + 1, user_id)

    def _fail(self, batch_id: uuid.UUID, reason: str) -> int:
        """Without committing. Return how many were still waiting."""
        return self._session.execute(
            update(ExplanationRequest)
            .where(*_still_waiting(batch_id))
            .values(status=ExplanationStatus.FAILED, failure_reason=reason)
            .execution_options(synchronize_session=False)
        ).rowcount

    def _prepare(
        self, run: RunView, views: Iterable[FindingView]
    ) -> tuple[dict, dict[str, _Material]]:
        """What Claude is told about the study, and about each finding by its code.

        Never the dataset, file names or people.
        """
        requirements = self._session.scalars(
            select(DocumentRequirement)
            .where(
                DocumentRequirement.document_id == run.run.document_id,
                DocumentRequirement.decision == RequirementDecision.CONFIRMED,
            )
            .order_by(DocumentRequirement.position)
        ).all()
        research_set = self._research_sets.get(run.run.version_id)
        passages = research_set.passages if research_set else []
        names = {r.id: f"R{number}" for number, r in enumerate(requirements, start=1)}
        drafts = [_describe(view, run, names, passages) for view in views]
        shared = {
            "study": {"project": run.project_name, "experiment": run.experiment_name},
            _METHODOLOGY: [],
            "incomplete": [_METHODOLOGY, _RESEARCH],
        }
        issues = [draft.issue for draft in drafts]
        space = Space(RUN_INSTRUCTIONS, {**shared, _RESEARCH: [], "issues": issues})

        # In the order of their importance: whatever comes last is left out first.
        described = {
            names[r.id]: {
                "id": names[r.id],
                "kind": r.kind.value,
                "statement": r.statement,
                "source": r.source,
            }
            for r in requirements
        }
        cited = {issue["requirement_id"] for issue in issues}
        chosen = {n for n in described if n in cited and space.take(described[n])}
        sent = _choose_passages(drafts, space)
        chosen |= {n for n in described if n not in cited and space.take(described[n])}

        shared[_METHODOLOGY] = [r for name, r in described.items() if name in chosen]
        left_out = len(described) - len(chosen)
        is_shortened = {
            _METHODOLOGY: left_out > 0,
            _RESEARCH: any(_id_of(p) not in sent for d in drafts for p, _ in d.related),
        }
        shared["incomplete"] = [part for part, is_true in is_shortened.items() if is_true]
        notes = []
        if left_out:
            notes = [_left_out(left_out, len(described), "confirmed requirement")]
        return shared, {
            draft.issue["issue_id"]: _finish(
                draft, shared, sent, notes, is_prepared=research_set is not None
            )
            for draft in drafts
        }

    def _ask(
        self, shared: dict, group: Sequence[_Material], consent: Consent
    ) -> "dict[str, _Accepted | ClaudeError]":
        research = {
            passage["id"]: passage
            for material in group
            for passage in material.issue[_RESEARCH]
        }
        issues = [
            material.issue | {_RESEARCH: [p["id"] for p in material.issue[_RESEARCH]]}
            for material in group
        ]
        content = {**shared, _RESEARCH: list(research.values()), "issues": issues}
        reply = self._claude.ask(
            RUN_INSTRUCTIONS, to_json(content), consent=consent
        )
        answers: dict[str, list[IssueAnswer]] = {}
        for answer in reply.answer.explanations:
            answers.setdefault(answer.issue_id, []).append(answer)
        return {
            material.issue["issue_id"]: _check(
                answers.get(material.issue["issue_id"], []), material, reply.model
            )
            for material in group
        }

    def _save(
        self,
        batch_id: uuid.UUID,
        number: int,
        group: Iterable[FindingView],
        materials: dict[str, _Material],
        outcomes: "dict[str, _Accepted | ClaudeError]",
        outage: ClaudeError | None,
        user_id: str,
    ) -> None:
        """Save the group and queue the next one, or neither.

        An ``outage`` would only happen again, so then the others are not sent.
        """
        completed = given_back = 0
        with self._saving():
            for view in group:
                outcome, finding_id = outcomes[view.id], view.finding.id
                is_failed = isinstance(outcome, ClaudeError)
                is_ours = self._session.execute(
                    update(ExplanationRequest)
                    .where(
                        *_still_waiting(_sent_id(batch_id)),
                        ExplanationRequest.finding_id == finding_id,
                    )
                    .values(
                        status=ExplanationStatus.FAILED
                        if is_failed
                        else ExplanationStatus.COMPLETED,
                        failure_reason=outcome.message if is_failed else None,
                    )
                    .execution_options(synchronize_session=False)
                ).rowcount
                if not is_ours:
                    continue
                if is_failed:
                    given_back += outcome.code in _NOT_ANSWERED
                    continue
                completed += 1
                last = self._session.scalar(
                    select(func.max(FindingExplanation.version)).where(
                        FindingExplanation.finding_id == finding_id
                    )
                )
                self._session.add(
                    FindingExplanation(
                        finding_id=finding_id,
                        version=(last or 0) + 1,
                        content=outcome.content,
                        passages=materials[view.id].passages,
                        model=outcome.model,
                        prompt_version=RUN_PROMPT_VERSION,
                        requested_by=user_id,
                        generated_at=utc_now(),
                    )
                )
            if outage:
                given_back += self._fail(batch_id, outage.message)
            else:
                self._add_next(batch_id, number, user_id)
            if given_back:
                self._usage.give_back_explanations(batch_id, given_back)
        logger.info(
            "Explanations saved batch=%s group=%d completed=%d of %d",
            batch_id,
            number,
            completed,
            len(outcomes),
        )

    def mark_failed(self, batch_id: uuid.UUID, number: int, reason: str) -> None:
        """Without committing. Finished explanations stay."""
        if self._has_next(batch_id, number):
            return  # the next job has taken over what is left
        self._fail(_sent_id(batch_id), reason)
        if never_sent := self._fail(batch_id, reason):
            self._usage.give_back_explanations(batch_id, never_sent)

    # Helpers

    def _require_claude(self) -> None:
        if not self._claude.is_configured:
            raise ConflictError(
                "explanations_not_configured",
                "Explanations are not set up on this server. Your validation results "
                "are not affected.",
            )

    def _saving(self):
        return transaction(
            self._session,
            "explanations_in_progress",
            "These explanations are already being generated.",
        )


@dataclass(frozen=True)
class _Accepted:
    content: dict
    model: str


def _sent_id(batch_id: uuid.UUID) -> uuid.UUID:
    """Replaces the batch ID of findings right before they are sent to Claude."""
    return uuid.uuid5(batch_id, "sent")


def _job_id(batch_id: uuid.UUID, number: int) -> uuid.UUID:
    """The database refuses a second job for the same group."""
    return uuid.uuid5(batch_id, f"group {number}")


def _still_waiting(batch_id: uuid.UUID) -> tuple:
    return (
        ExplanationRequest.batch_id == batch_id,
        ExplanationRequest.status == ExplanationStatus.PENDING,
    )


def _describe(
    view: FindingView,
    run: RunView,
    requirement_names: dict[uuid.UUID, str],
    passages: Iterable[PassageView],
) -> _Draft:
    finding = view.finding
    variables = [
        item["variable"]
        for item in run.run.mappings
        if item["column"] == finding.column_name
    ]
    issue = {
        "issue_id": view.id,
        "check": finding.check_name,
        "severity": finding.severity.value,
        "found_by": "general" if is_general(finding.check_name) else "methodology",
        "title": finding.title,
        "description": finding.description,
        "rule": finding.rule,
        "requirement_id": requirement_names.get(finding.requirement_id),
        "column": finding.column_name,
        "variable": variables[0] if variables else None,
        "row_count": len(finding.rows),
        "rows": finding.rows[:_MAX_ROWS],
        "evidence": [
            # That one names files, and the passages themselves are supplied.
            item
            for item in finding.evidence
            if item["label"] != RELATED_RESEARCH
        ],
        _RESEARCH: [],
    }
    names = [finding.column_name, *variables] if finding.column_name else []
    return _Draft(issue, _related(names, passages))


def _choose_passages(drafts: Sequence[_Draft], space: Space) -> dict[str, dict]:
    """By their ID: the best one of each finding first, then the second ones, and so on."""
    mentions = Counter(_id_of(p) for draft in drafts for p, _ in draft.related)
    chosen, seen = {}, set()
    for rank in zip_longest(*(draft.related for draft in drafts)):
        for passage, _ in filter(None, rank):
            name = _id_of(passage)
            if name in seen:
                continue
            seen.add(name)
            described = {
                "id": name,
                "source": passage.passage.source,
                "text": passage.passage.text,
            }
            if space.take(described, mentions=mentions[name]):
                chosen[name] = described
    return chosen


def _finish(
    draft: _Draft,
    shared: dict,
    sent: dict[str, dict],
    notes: list[str],
    *,
    is_prepared: bool,
) -> _Material:
    """Only with what is really sent, because the answer is compared with it."""
    kept = [(p, terms) for p, terms in draft.related if _id_of(p) in sent]
    research = [sent[_id_of(p)] for p, _ in kept]
    issue = draft.issue | {_RESEARCH: research}
    return _Material(
        issue=issue,
        passages=[_copy(passage, terms) for passage, terms in kept],
        limitations=[
            *_limitations(is_prepared, len(kept), len(draft.related)),
            *notes,
        ],
        supplied=to_json({**shared, "issue": issue}),
        source_ids={item["id"] for item in [*shared[_METHODOLOGY], *research]},
    )


def _id_of(view: PassageView) -> str:
    return f"B{view.passage.position}"


def _related(
    names: Sequence[str], passages: Iterable[PassageView]
) -> list[tuple[PassageView, list[str]]]:
    """The passages that mention this column or its variable, and the terms they share."""
    known = search_terms(names)
    found = [(p, [t for t in p.passage.matched_terms if t in known]) for p in passages]
    return [(passage, terms) for passage, terms in found if terms]


def _copy(view: PassageView, terms: list[str]) -> dict:
    return {
        "id": str(view.passage.id),
        "document_id": str(view.document.id),
        "filename": view.file.original_filename,
        "document_version": view.file.version,
        "category": view.document.category.value,
        "source": view.passage.source,
        "text": view.passage.text,
        "matched_terms": terms,
        "relevance": view.passage.relevance,
    }


def _limitations(is_prepared: bool, count: int, related: int) -> list[str]:
    """Always true, so they don't depend on what Claude writes.

    ``count`` of the ``related`` passages are sent.
    """
    if not is_prepared:
        background = (
            "No Research Set was prepared for this dataset version, so your research "
            "context could not be used."
        )
    elif related == 0:
        background = (
            "No passage in the Research Set relates to this finding, so your research "
            "context does not support the possible causes."
        )
    elif count == 0:
        background = "Your research context could not be used for this finding."
    else:
        background = (
            f"{count} passage{' gives' if count == 1 else 's give'} background from your "
            "research context. That is not verified methodology and does not confirm a "
            "cause."
        )
    limitations = [
        "This rests on the finding and its recorded evidence, not on the full dataset.",
        background,
    ]
    if count < related:
        limitations.append(_left_out(related - count, related, "related passage"))
    return limitations


def _left_out(count: int, total: int, noun: str) -> str:
    return (
        f"{count} of {total} {noun}{'' if total == 1 else 's'} "
        f"{'was' if count == 1 else 'were'} not sent to Claude, because the request would "
        "have been too long."
    )


def _check(
    answers: Sequence[IssueAnswer], material: _Material, model: str
) -> _Accepted | ClaudeError:
    problem = "missing_or_repeated"
    if len(answers) == 1:
        [answer] = answers
        problem = find_problem(
            answer, supplied=material.supplied, source_ids=material.source_ids
        )
    if problem:
        logger.warning(
            "Explanation refused finding=%s why=%s", material.issue["issue_id"], problem
        )
        return ClaudeError(
            "explanation_not_reliable",
            "Claude's explanation did not pass the reliability checks, so it is not "
            "shown. Try again.",
        )
    limitations = material.limitations
    if answer.uncertainty is not None:
        limitations = [*limitations, answer.uncertainty]
    return _Accepted(
        {
            "detected": answer.explanation,
            "significance": answer.implications,
            "causes": answer.possible_causes
            or ["The recorded information does not point to a particular cause."],
            "investigations": answer.recommendations,
            "limitations": limitations,
        },
        model,
    )


def register_explanation_jobs(
    jobs: JobQueue, storage: OriginalStorage, settings: Settings, claude: ClaudeClient
) -> None:
    def service(session: Session) -> FindingExplanationService:
        versions = DatasetVersionService(session, storage, settings, jobs)
        mappings = VariableMappingService(session, versions)
        research_sets = ResearchSetService(session, versions, mappings)
        usage = UsageLimits(session, settings)
        runs = DatasetRunService(
            session, versions, mappings, research_sets, jobs, usage
        )
        return FindingExplanationService(
            session, runs, research_sets, jobs, claude, usage, ConsentService(session)
        )

    def run(session: Session, payload: dict) -> None:
        service(session).process(*group_of(payload))

    def on_failure(session: Session, payload: dict, failure: JobFailure) -> None:
        service(session).mark_failed(*group_of(payload), failure.message)

    # Jobs from before there were groups have no number.
    def group_of(payload: dict) -> tuple[uuid.UUID, int]:
        return uuid.UUID(payload["batch_id"]), payload.get("group", 1)

    jobs.register(EXPLAIN_FINDINGS, JobKind(run, on_failure, lane="explanations"))
