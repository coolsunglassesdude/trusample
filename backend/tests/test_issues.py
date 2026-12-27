"""The consolidated issue report of a validation run."""

import uuid

import pytest
from sqlalchemy import text
from test_mapping import assert_error, lab  # noqa: F401  (lab is a fixture)
from test_validation import (  # noqa: F401  (check is a fixture)
    GOOD,
    HEIGHT,
    check,
    interval,
)

from app.database.models import (
    Severity,
    SourceEngine,
    ValidationIssue,
    ValidationRun,
)
from app.issues.consolidation import consolidate, count_severities
from app.validation import service as service_module
from app.validation.service import IssueView

# ruff: noqa: F811  (fixtures are used by name)

TWO_VARIABLES = [
    {"position": 1, "role": "sample_id"},
    {"position": 2, "role": "timestamp"},
    {"position": 3, "role": "variable", "variable": "Height"},
    {"position": 4, "role": "variable", "variable": "Width"},
]
VARIABLES = [("variable", {"name": name}) for name in ("Height", "Width")]
SHARED = {
    "run_id", "position", "issue_type", "severity", "source_engine", "check_name",
    "detection_method", "rule", "column_position", "column_name", "row_count", "rows",
    "examples", "requirement",
}  # fmt: skip


@pytest.fixture
def report(lab):
    def get(run_id, **params):
        url = f"{lab.base}/validation-runs/{run_id}/report"
        response = lab.client.get(url, params={"limit": 200, **params})
        assert response.status_code == 200, response.text
        return response.json()

    return get


def table(*rows):
    return "Plant ID,Date,Height,Width\n" + "".join(f"{row}\n" for row in rows)


def intervals(body):
    return [
        issue
        for issue in body["issues"]
        if issue["issue_type"] == "measurement_interval_mismatch"
    ]


def test_report_keeps_every_link(check, lab, report):
    check(GOOD + "P3,Dark,oops,x\n", HEIGHT, ("sample_size", {"count": 9}))
    body = report(check.run["id"])

    assert body["run"] == check.run  # with its rules, methodology, mapping and checks
    assert body["dataset_file"]["version"] == 1
    assert body["dataset_file"]["original_filename"] == "plants.csv"
    # Nothing here is a duplicate, so each finding is one issue, exactly as recorded.
    recorded = check.issues(check.run["id"], limit=200)
    dataset_id = check.run["dataset_id"]
    assert body["issues"] == [
        issue | {"dataset_id": dataset_id, "duplicates": []} for issue in recorded
    ]
    assert body["totals"] == check.run["totals"]
    assert {issue["source_engine"] for issue in recorded} == {"general", "methodology"}
    [size] = [i for i in body["issues"] if i["issue_type"] == "sample_size_mismatch"]
    assert (size["methodology_version"], size["requirement"]["value"]["count"]) == (1, 9)


def test_one_missed_visit_is_one_issue(check, report):
    content = table("P1,2026-01-01,5,1", "P1,2026-01-02,5,2", "P1,2026-01-05,5,3")
    check(content, *VARIABLES, interval(1, "day"), columns=TWO_VARIABLES)
    recorded = {issue["id"]: issue for issue in check.issues(check.run["id"])}
    assert check.run["totals"]["warning"] == 2

    body = report(check.run["id"])
    [issue] = intervals(body)
    [duplicate] = issue["duplicates"]
    assert body["totals"] == {"error": 0, "warning": 1, "information": 0}
    assert (body["total"], body["run"]["totals"]["warning"]) == (1, 2)
    assert (issue["rows"], issue["severity"]) == ([4], "warning")
    # Both findings can still be traced and keep their own evidence.
    for shown in (issue, duplicate):
        original = recorded[shown["id"]]
        assert shown["description"] == original["description"]
        assert shown["evidence"] == original["evidence"]
    found = {issue["evidence"]["variable"], duplicate["evidence"]["variable"]}
    assert found == {"Height", "Width"}
    # The stored findings are untouched, and a second report is the same.
    assert {i["id"]: i for i in check.issues(check.run["id"])} == recorded
    assert report(check.run["id"]) == body


def test_different_gaps_at_the_same_row_are_not_merged(check, report):
    # Width was blank on 2 January, so its gap to 5 January is longer.
    content = table("P1,2026-01-01,5,1", "P1,2026-01-02,5,", "P1,2026-01-05,5,3")
    check(content, *VARIABLES, interval(1, "day"), columns=TWO_VARIABLES)
    issues = intervals(report(check.run["id"]))
    assert [issue["rows"] for issue in issues] == [[4], [4]]
    assert {issue["examples"][0]["value"] for issue in issues} == {"3 days", "4 days"}


def test_gaps_that_are_not_all_shown_are_not_merged(check, report):
    rows = [f"P{i},2026-01-0{day},5,{i}" for i in range(21) for day in (1, 5)]
    check(table(*rows), *VARIABLES, interval(1, "day"), columns=TWO_VARIABLES)
    issues = intervals(report(check.run["id"]))
    assert [issue["row_count"] for issue in issues] == [21, 21]


def test_related_problems_in_one_place_stay_separate(check, report):
    # The same row is outside the range and at the wrong time.
    content = table("P1,2026-01-01,5,5", "P1,2026-01-05,99,99")
    limits = [("expected_range", {"variable": n, "max": 9}) for n in ("Height", "Width")]
    check(content, *VARIABLES, *limits, interval(1, "day"), columns=TWO_VARIABLES)
    body = report(check.run["id"])
    types = [(i["issue_type"], i["column_name"]) for i in body["issues"]]
    assert sorted(types) == [
        ("measurement_interval_mismatch", "Date"),
        ("outside_expected_range", "Height"),
        ("outside_expected_range", "Width"),
    ]
    assert body["totals"] == {"error": 2, "warning": 1, "information": 0}


def test_pages_keep_order_and_overall_totals(check, report):
    check(GOOD + "P3,Dark,oops,x\n,,,\nP4,,,\n", HEIGHT, ("sample_size", {"count": 9}))
    whole = report(check.run["id"])
    assert whole["total"] == len(whole["issues"]) > 3
    order = ["error", "warning", "information"]
    severities = [issue["severity"] for issue in whole["issues"]]
    assert severities == sorted(severities, key=order.index)
    assert whole["totals"] == {name: severities.count(name) for name in order}
    page = report(check.run["id"], limit=2, offset=1)
    assert page == whole | {"issues": whole["issues"][1:3]}


def test_clean_run_has_an_empty_report(check, report):
    check(GOOD, HEIGHT)
    body = report(check.run["id"])
    assert (body["issues"], body["total"]) == ([], 0)
    assert any(not c["ran"] for c in body["run"]["checks"])  # still says what did not run


def test_failed_run_has_no_report(lab, monkeypatch):
    dataset_id = lab.register(GOOD.encode())

    def crash(*_args):
        raise RuntimeError

    monkeypatch.setattr(service_module, "run_general_checks", crash)
    url = f"{lab.base}/datasets/{dataset_id}/validation-runs"
    run = lab.client.post(url).json()
    response = lab.client.get(f"{lab.base}/validation-runs/{run['id']}/report")
    assert_error(response, 409, "run_not_completed")


@pytest.mark.parametrize(
    "damage",
    [
        "UPDATE validation_issues SET severity = 'fatal' WHERE position = 1",
        "UPDATE validation_issues SET source_engine = 'claude' WHERE position = 1",
        "UPDATE validation_issues SET severity = 'information' WHERE position = 1",
        "UPDATE validation_issues SET rule = ' ' WHERE position = 1",
        "UPDATE validation_issues SET row_count = 77 WHERE position = 1",
        "DELETE FROM validation_issues WHERE position = 1",
        "UPDATE validation_runs SET methodology_version_id = NULL",
    ],
)
def test_damaged_findings_are_never_left_out_silently(check, lab, damage):
    check(GOOD, HEIGHT, ("sample_size", {"count": 9}))
    with lab.env.client.app.state.session_factory() as session:
        assert session.execute(text(damage)).rowcount
        session.commit()
    url = f"{lab.base}/validation-runs/{check.run['id']}/report"
    assert_error(lab.client.get(url), 409, "invalid_findings")


def test_access_and_isolation(check, lab, other_project):
    check(GOOD, HEIGHT)
    path = f"validation-runs/{check.run['id']}/report"
    response = lab.client.get(f"/api/projects/{other_project}/{path}")
    assert_error(response, 404, "validation_run_not_found")
    response = lab.client.get(f"{lab.base}/{path}", headers={"X-User-Id": "mallory"})
    assert response.status_code == 403


# The merging rule on its own


def make_views(*changes):
    """A run whose findings are identical apart from the given changes."""
    run = ValidationRun(
        id=uuid.uuid4(), error_count=0, warning_count=0, information_count=0
    )
    views = []
    for position, change in enumerate(changes, start=1):
        fields = {
            "issue_type": "outside_expected_range", "severity": Severity.WARNING,
            "source_engine": SourceEngine.GENERAL, "check_name": "c",
            "description": "d", "detection_method": "m", "rule": "r",
            "column_position": 1, "row_count": 1, "rows": [2],
            "examples": [{"row": 2, "value": 1}], "evidence": {"limit": 1},
        } | change  # fmt: skip
        issue = ValidationIssue(
            id=uuid.uuid4(), run_id=run.id, position=position, **fields
        )
        name = f"{issue.severity.value}_count"
        setattr(run, name, getattr(run, name) + 1)
        views.append(IssueView(issue, None, None))
    return run, views


def test_identical_findings_are_merged_into_the_first():
    run, views = make_views({}, {"rows": [3]}, {})
    issues = consolidate(run, views[::-1])
    assert [issue.view.issue for issue in issues] == [views[0].issue, views[1].issue]
    assert issues[0].duplicates == [views[2].issue]
    assert count_severities(issues)[Severity.WARNING] == 2


@pytest.mark.parametrize(
    "change",
    [
        {"severity": Severity.ERROR},
        {"source_engine": SourceEngine.METHODOLOGY},
        {"issue_type": "other"},
        {"check_name": "other"},
        {"description": "other"},
        {"detection_method": "other"},
        {"rule": "other"},
        {"column_position": 2},
        {"rows": [3]},
        {"examples": [{"row": 2, "value": 5}]},
        {"evidence": {"limit": 2}},
        # Naming a variable matters, except for a shared missed measurement.
        {"evidence": {"limit": 1, "variable": "Height"}},
    ],
)
def test_any_difference_keeps_findings_apart(change):
    run, views = make_views({}, change)
    issues = consolidate(run, views)
    assert len(issues) == 2
    assert {issue.view.issue.severity for issue in issues} == {
        view.issue.severity for view in views
    }
