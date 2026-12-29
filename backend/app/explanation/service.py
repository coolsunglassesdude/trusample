"""Asks Claude to explain consolidated issues, and stores the checked explanations.

Explanations are kept apart from validation results. If Claude fails, the findings and
the report stay exactly as they were.
"""

import logging
import uuid
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

from sqlalchemy.orm import Session

from app.config import Settings
from app.database.explanation_repositories import ExplanationRepository
from app.database.models import ExplanationStatus, IssueExplanation, utc_now
from app.explanation.checks import ExplanationText, find_problem
from app.explanation.client import ClaudeClient, ClaudeError, Reply
from app.explanation.consent import Consent, ConsentService
from app.explanation.context import Context, ContextBuilder
from app.explanation.prompt import INSTRUCTIONS, PROMPT_VERSION
from app.ingestion.storage import OriginalStorage
from app.issues.consolidation import ConsolidatedIssue
from app.issues.service import IssueReport, IssueReportService
from app.project_brain.errors import ConflictError
from app.project_brain.transactions import transaction

# Log IDs, counts and codes only: explanations hold research content.
logger = logging.getLogger(__name__)

# One request to Claude, so that an answer takes a minute or two at most.
ISSUES_PER_REQUEST = 10
# Longer than a request can take, so the server must have stopped during it.
_ABANDONED_AFTER = timedelta(minutes=20)


@dataclass(frozen=True)
class ExplainedIssue:
    issue: ConsolidatedIssue
    explanation: IssueExplanation | None  # None if never requested


@dataclass(frozen=True)
class ExplanationView:
    report: IssueReport
    issues: list[ExplainedIssue]  # in the report's order


class ExplanationService:
    """Callers must already have checked access to the project."""

    def __init__(
        self,
        session: Session,
        storage: OriginalStorage,
        settings: Settings,
        claude: ClaudeClient,
    ):
        self._session = session
        self._claude = claude
        self._consents = ConsentService(session)
        self._reports = IssueReportService(session, storage, settings)
        self._contexts = ContextBuilder(session)
        self._explanations = ExplanationRepository(session)

    def get(self, project_id: uuid.UUID, run_id: uuid.UUID) -> ExplanationView:
        return self._view(self._reports.get(project_id, run_id))

    def explain(
        self, project_id: uuid.UUID, run_id: uuid.UUID, *, user_id: str
    ) -> ExplanationView:
        """Explain the next issues that have no explanation, most severe first.

        If Claude fails, those issues are marked as failed and can be tried again.
        """
        if not self._claude.is_configured:
            raise ConflictError(
                "explanations_not_configured",
                "Explanations are not set up on this server. The validation report is "
                "still available.",
            )
        report = self._reports.get(project_id, run_id)
        waiting = [
            item.issue for item in self._view(report).issues if _can_start(item)
        ][:ISSUES_PER_REQUEST]
        if not waiting:
            return self._view(report)

        context = self._contexts.build(report, waiting)
        while context.is_too_long and len(waiting) > 1:
            waiting = waiting[: len(waiting) // 2]
            context = self._contexts.build(report, waiting)
        # Saved before asking, so that nobody pays twice for the same issues. This also
        # ends the transaction, so none is open while Claude answers.
        records, consent = self._claim(run_id, waiting, user_id)
        try:
            reply = self._claude.ask(INSTRUCTIONS, context.content, consent=consent)
            outcomes = _check(reply, context, records)
        except Exception as error:  # nothing may stay "pending"
            if not isinstance(error, ClaudeError):
                logger.error("Explaining failed error=%s", type(error).__name__)
                error = ClaudeError(
                    "explanation_failed", "The explanation could not be created."
                )
            outcomes = dict.fromkeys(records, error)
        self._save(records, outcomes)
        logger.info(
            "Explanations run=%s completed=%d failed=%d",
            run_id,
            sum(r.status is ExplanationStatus.COMPLETED for r in records.values()),
            sum(r.status is ExplanationStatus.FAILED for r in records.values()),
        )
        return self._view(report)

    def _view(self, report: IssueReport) -> ExplanationView:
        stored = self._explanations.for_run(report.run.run.id)
        return ExplanationView(
            report,
            [
                ExplainedIssue(issue, stored.get(issue.view.issue.id))
                for issue in report.issues
            ],
        )

    def _claim(
        self, run_id: uuid.UUID, issues: Sequence[ConsolidatedIssue], user_id: str
    ) -> tuple[dict[str, IssueExplanation], Consent]:
        """Mark the issues as pending. Return the records by issue ID.

        Refused without consent to send them to Claude.
        """
        records = {
            str(issue.view.issue.id): IssueExplanation(
                run_id=run_id,
                issue_id=issue.view.issue.id,
                status=ExplanationStatus.PENDING,
                prompt_version=PROMPT_VERSION,
                requested_by=user_id,
            )
            for issue in issues
        }
        with self._saving():
            consent = self._consents.require(user_id)
            self._explanations.replace_unfinished(
                list(records.values()), abandoned_before=utc_now() - _ABANDONED_AFTER
            )
        return records, consent

    def _save(
        self,
        records: dict[str, IssueExplanation],
        outcomes: "dict[str, _Accepted | ClaudeError]",
    ) -> None:
        with self._saving():
            for issue_id, record in records.items():
                outcome = outcomes[issue_id]
                if isinstance(outcome, ClaudeError):
                    record.status = ExplanationStatus.FAILED
                    record.error_code = outcome.code
                    record.error_message = outcome.message
                else:
                    record.status = ExplanationStatus.COMPLETED
                    record.content = outcome.content
                    record.sources = outcome.sources
                    record.model = outcome.model
                record.finished_at = utc_now()

    def _saving(self):
        return transaction(
            self._session,
            "explanations_in_progress",
            "These issues are already being explained. Reload in a moment.",
        )


@dataclass(frozen=True)
class _Accepted:
    content: dict
    sources: list[dict]
    model: str


def _can_start(item: ExplainedIssue) -> bool:
    record = item.explanation
    return (
        record is None
        or record.status is ExplanationStatus.FAILED
        or (
            record.status is ExplanationStatus.PENDING
            and _as_utc(record.created_at) < utc_now() - _ABANDONED_AFTER
        )
    )


def _as_utc(value: datetime) -> datetime:
    # SQLite returns times without their zone.
    return value if value.tzinfo else value.replace(tzinfo=timezone.utc)


def _check(
    reply: Reply, context: Context, requested: Sequence[str]
) -> dict[str, _Accepted | ClaudeError]:
    """Decide for each requested issue. Answers about anything else are dropped."""
    answers: dict[str, list] = {issue_id: [] for issue_id in requested}
    for answer in reply.answer.explanations:
        if answer.issue_id in answers:
            answers[answer.issue_id].append(answer)
        else:
            logger.warning("Claude explained an issue that was not requested")

    outcomes: dict[str, _Accepted | ClaudeError] = {}
    for issue_id, found in answers.items():
        problem = "missing_or_repeated"
        if len(found) == 1:
            [answer] = found
            problem = find_problem(
                answer, supplied=context.content, source_ids=context.sources
            )
        if problem:
            logger.warning("Explanation refused issue=%s why=%s", issue_id, problem)
            outcomes[issue_id] = ClaudeError(
                "explanation_not_reliable",
                "Claude's explanation did not pass the reliability checks, so it is "
                "not shown. Try again.",
            )
            continue
        outcomes[issue_id] = _Accepted(
            answer.model_dump(
                include=set(ExplanationText.model_fields) - {"source_ids"}
            ),
            [context.sources[key] for key in dict.fromkeys(answer.source_ids)],
            reply.model,
        )
    return outcomes
