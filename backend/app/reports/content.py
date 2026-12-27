"""What a report says, as in the frontend's ``src/services/mock/report-content.ts``.

Everything comes from the stored records. A section holds a level and a title, and any of
``paragraphs``, ``facts`` and ``items``, which are shown in this order.
"""

from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime, timezone

from app.checks.service import FindingView, RunView, is_general
from app.checks.wording import count_of
from app.database.models import (
    DatasetRun,
    FeedbackRating,
    FindingExplanation,
    FindingReviewStatus,
    Project,
    ReportType,
    Severity,
    ValidationType,
    run_code,
)
from app.dataset.versions import VersionView
from app.explanation.findings import RunExplanationsView

# More would fill pages without helping anyone. TruSample itself shows all of them.
MAX_ROWS = 500

# The names below are those of the frontend's ``src/utils/labels.ts``.
_TYPES = {
    ReportType.VALIDATION: "Validation Report",
    ReportType.EXPLANATIONS: "AI Explanation Report",
    ReportType.COMBINED: "Combined Research Data Quality Report",
}
_VALIDATION_TYPES = {
    ValidationType.BOTH: "Both",
    ValidationType.GENERAL: "General only",
    ValidationType.METHODOLOGY: "Methodology only",
}
_CHECKS = {
    "missing_data": "Missing data",
    "duplicate_records": "Duplicate records",
    "types_formats": "Data types and formats",
    "range_logic": "Range and logical checks",
    "statistical_anomalies": "Statistical anomalies",
    "data_consistency": "Data consistency",
    "sample_size": "Sample size",
    "required_variables": "Required variables",
    "groups_conditions": "Groups and conditions",
    "measurement_frequency": "Measurement frequency",
    "experiment_duration": "Experiment duration",
    "measurement_units": "Measurement units",
    "expected_ranges": "Expected ranges",
}
_SEVERITIES = {  # one and several
    Severity.ERROR: ("Error", "Errors"),
    Severity.WARNING: ("Warning", "Warnings"),
    Severity.INFORMATION: ("Information", "Information"),
    Severity.NEEDS_REVIEW: ("Needs review", "Needs review"),
}
_REVIEWS = {
    FindingReviewStatus.NOT_REVIEWED: "Not reviewed",
    FindingReviewStatus.REVIEWED: "Reviewed",
    FindingReviewStatus.ACTION_REQUIRED: "Action required",
    FindingReviewStatus.NOT_APPLICABLE: "Not applicable",
}
_FEEDBACK = {
    FeedbackRating.HELPFUL: "Helpful",
    FeedbackRating.INSUFFICIENT: "Insufficient explanation",
    FeedbackRating.INVESTIGATE: "Needs further investigation",
}
_CATEGORIES = {
    "methodology": "Experimental Methodology",
    "research_context": "Additional Research Context & Research Data",
}
_MONTHS = (
    "Jan", "Feb", "Mar", "Apr", "May", "Jun",
    "Jul", "Aug", "Sep", "Oct", "Nov", "Dec",
)  # fmt: skip
_FOUND = "Detected by Python and shown as recorded. The review status is the researcher's own."
_NOT_FACTS = (
    "Explanations suggest possibilities and are not confirmed facts. They do not change "
    "the findings."
)
_FOUND_NOTHING = (
    "The enabled checks found nothing to report. This does not prove that the data is "
    "correct."
)


@dataclass(frozen=True)
class Source:
    """The records that a report is about."""

    project: Project
    dataset: VersionView
    explanations: RunExplanationsView  # with the run and its findings

    @property
    def run(self) -> RunView:
        return self.explanations.results.run

    @property
    def findings(self) -> Sequence[FindingView]:
        return self.explanations.results.findings

    @property
    def latest(self) -> list[tuple[FindingView, FindingExplanation]]:
        """The newest explanation of each finding that has one."""
        return [
            (item.finding, item.versions[0])
            for item in self.explanations.findings
            if item.versions
        ]


@dataclass(frozen=True)
class ReportContent:
    name: str
    summary: str
    sections: list[dict]


def includes_explanations(type: ReportType) -> bool:
    return type is not ReportType.VALIDATION


def write_content(
    source: Source, type: ReportType, *, code: str, version: int, requested_at: datetime
) -> ReportContent:
    findings, latest = source.findings, source.latest
    counts = Counter(view.finding.severity for view in findings)
    dataset = f"{source.run.dataset.name} v{source.run.version}"
    explained = (
        f"{len(latest)} of {count_of(len(findings), 'finding')} "
        f"{'has' if len(latest) == 1 else 'have'} an AI explanation."
    )

    sections = [
        {
            "level": 1,
            "title": "About this report",
            "paragraphs": [
                (
                    "Written by TruSample from the stored records of one validation run, "
                    "as they were when the report was requested. Later reviews and "
                    "explanations do not change it."
                )
            ],
            "facts": _facts(
                ("Report", f"{code}, version {version}"),
                ("Requested", format_time(requested_at)),
                ("Project", source.project.name),
                ("Research category", source.project.category.value),
                ("Experiment", source.run.experiment_name),
                (
                    "AI explanations",
                    "Included" if includes_explanations(type) else "Not included",
                ),
            ),
        },
        _describe_dataset(source.dataset, dataset),
        _describe_run(source.run),
        {
            "level": 1,
            "title": "Findings by severity",
            "facts": _facts(
                *(
                    (many, str(counts[severity]))
                    for severity, (_, many) in _SEVERITIES.items()
                )
            ),
        },
    ]
    if type is not ReportType.EXPLANATIONS:
        sections.append(
            {
                "level": 1,
                "title": "Validation findings",
                "paragraphs": [_FOUND if findings else _FOUND_NOTHING],
            }
        )
        sections += map(_describe_finding, findings)
    if includes_explanations(type):
        sections.append(
            {
                "level": 1,
                "title": "AI explanations",
                "paragraphs": [f"{explained} {_NOT_FACTS}"],
            }
        )
        for finding, explanation in latest:
            sections += _describe_explanation(finding, explanation)
        sections += _describe_research([explanation for _, explanation in latest])

    breakdown = ", ".join(
        f"{counts[severity]} {(one if counts[severity] == 1 else many).lower()}"
        for severity, (one, many) in _SEVERITIES.items()
    )
    unreviewed = sum(
        view.review is FindingReviewStatus.NOT_REVIEWED for view in findings
    )
    summary = (
        f"{count_of(len(findings), 'finding')}: {breakdown}. "
        f"{unreviewed} not reviewed yet."
    )
    if includes_explanations(type):
        summary += f" {explained}"
    return ReportContent(f"{_TYPES[type]}: {dataset}", summary, sections)


def _describe_dataset(view: VersionView, name: str) -> dict:
    size = format_bytes(view.file.size_bytes)
    facts = _facts(
        ("Dataset", name),
        ("File", f"{view.file.original_filename}, {size}"),
        ("Uploaded", format_time(view.file.uploaded_at)),
    )
    if view.profile:
        rows = count_of(view.profile.row_count, "row")
        columns = count_of(len(view.profile.columns), "column")
        facts += _facts(("Contents", f"{rows}, {columns}"))
    return {"level": 1, "title": "Dataset", "facts": facts}


def _describe_run(view: RunView) -> dict:
    run: DatasetRun = view.run
    methodology = view.methodology
    facts = _facts(
        ("Run", run_code(run.number)),
        ("Validation type", _VALIDATION_TYPES[run.type]),
        (
            "Methodology",
            f"{methodology.filename} v{methodology.version}"
            if methodology
            else "Not used",
        ),
        ("Started", format_time(run.started_at)),
        ("Finished", format_time(run.completed_at)),
        ("Checks", ", ".join(_CHECKS[item["check"]] for item in run.checks)),
    )
    if run.mappings:
        mapping = "; ".join(f"{m['column']} is {m['variable']}" for m in run.mappings)
        facts += _facts(("Column mapping", mapping))
    return {"level": 1, "title": "Validation run", "facts": facts}


def _describe_finding(view: FindingView) -> dict:
    finding, requirement = view.finding, view.requirement
    engine = (
        "General Data Validation"
        if is_general(finding.check_name)
        else "Methodology Reference Validation"
    )
    facts = _facts(
        ("Finding ID", view.id),
        ("Severity", _SEVERITIES[finding.severity][0]),
        ("Source", f"{engine}, {_CHECKS[finding.check_name]}"),
        ("Affected column", finding.column_name or "Not limited to one column"),
    )
    if finding.rows:
        rows = ", ".join(map(str, finding.rows[:MAX_ROWS]))
        if (more := len(finding.rows) - MAX_ROWS) > 0:
            rows += f" and {more:,} more, listed in TruSample"
        facts += _facts(("Affected rows", rows))
    facts += finding.evidence
    facts += _facts(("Detection rule", finding.rule))
    if requirement:
        place = requirement.source or "added by the researcher"
        facts += _facts(("Verified requirement", f"{requirement.statement} ({place})"))
    facts += _facts(("Researcher review", _REVIEWS[view.review]))
    return {
        "level": 2,
        "title": finding.title,
        "paragraphs": [finding.description],
        "facts": facts,
    }


def _describe_explanation(
    view: FindingView, explanation: FindingExplanation
) -> list[dict]:
    content = explanation.content
    written = format_time(explanation.generated_at)
    facts = _facts(
        ("Finding ID", view.id),
        ("Severity from Python", _SEVERITIES[view.finding.severity][0]),
        ("Explanation", f"Version {explanation.version}, {written}"),
        ("Written by", explanation.model),
    )
    if explanation.feedback_rating:
        feedback = _FEEDBACK[explanation.feedback_rating]
        if explanation.feedback_note:
            feedback += f": {explanation.feedback_note}"
        facts += _facts(("Researcher feedback", feedback))
    sources = [f"Source: {_describe_passage(p)}" for p in explanation.passages]
    return [
        {"level": 2, "title": view.finding.title, "facts": facts},
        _part("What was detected?", paragraphs=[content["detected"]]),
        _part("Why does this matter?", paragraphs=[content["significance"]]),
        _part("Possible causes (not confirmed)", items=content["causes"]),
        _part("Recommended investigations", items=content["investigations"]),
        _part("Evidence and limitations", items=[*content["limitations"], *sources]),
    ]


def _part(title: str, **below) -> dict:
    return {"level": 3, "title": title, **below}


def _describe_research(explanations: Sequence[FindingExplanation]) -> list[dict]:
    passages = {p["id"]: p for item in explanations for p in item.passages}
    text = (
        "Background from the project's Research Set. It is not verified methodology and "
        "was not used as a validation rule."
        if passages
        else "No relevant passages were found in the Research Set."
    )
    return [
        {"level": 1, "title": "Research evidence", "paragraphs": [text]},
        *(
            {
                "level": 2,
                "title": _describe_passage(passage),
                "paragraphs": [passage["text"]],
                "facts": _facts(("Source type", _CATEGORIES[passage["category"]])),
            }
            for passage in passages.values()
        ),
    ]


def _describe_passage(passage: dict) -> str:
    return f"{passage['filename']} v{passage['document_version']}, {passage['source']}"


def _facts(*pairs: tuple[str, str]) -> list[dict]:
    return [{"label": label, "value": value} for label, value in pairs]


def format_time(value: datetime) -> str:
    """The researcher's time zone is unknown here, so it is named."""
    # SQLite returns times without their zone.
    if value.tzinfo:
        value = value.astimezone(timezone.utc)
    return f"{value.day} {_MONTHS[value.month - 1]} {value.year}, {value:%H:%M} UTC"


def format_bytes(size: int) -> str:
    if size < 1024:
        return f"{size} B"
    if size < 1024**2:
        return f"{int(size / 1024 + 0.5)} KB"
    return f"{size / 1024**2:.1f} MB"
