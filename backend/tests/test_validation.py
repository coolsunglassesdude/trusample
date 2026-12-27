"""Validation runs: general checks, methodology checks, and their records."""

import hashlib
import io
import logging
import uuid

import pytest
from openpyxl import Workbook
from test_mapping import assert_error, lab  # noqa: F401  (lab is a fixture)
from test_preparation import build

from app.database.models import ColumnRole, Severity
from app.dataset.preparation import PreparationService
from app.validation import service as service_module
from app.validation.general import run_general_checks
from app.validation.units import equivalent, possible_conversion

ID, GROUP, TIME, VARIABLE = (
    ColumnRole.SAMPLE_ID, ColumnRole.GROUP, ColumnRole.TIMESTAMP, ColumnRole.VARIABLE,
)  # fmt: skip


# General checks


def general(content, *roles, **options):
    findings, results = run_general_checks(build(content, *roles, **options))
    general.results = {result.check: result.not_run_reason for result in results}
    return {finding.issue_type: finding for finding in findings}


def test_clean_data_has_no_findings():
    content = "id,when,h\nP1,2026-01-01,1\nP1,2026-01-02,2\nP2,2026-01-01,3\n"
    assert general(content, ID, TIME, VARIABLE) == {}


def test_missing_data_severity_depends_on_the_column():
    found, _ = run_general_checks(
        build("id,h,note,none\nP1,1,x,\n,2,,\nP3,,y,\n\nP5,3,z,\n", ID, VARIABLE, None, None)
    )
    missing = {(f.issue_type, f.column and f.column.position): f for f in found}
    severities = {key: (f.severity, f.rows) for key, f in missing.items()}
    assert severities == {
        ("missing_values", 1): (Severity.ERROR, [3]),
        ("missing_values", 2): (Severity.WARNING, [4]),
        # Not automatically an error, or even a warning, without a reason.
        ("missing_values", 3): (Severity.INFORMATION, [3]),
        ("empty_column", 4): (Severity.INFORMATION, [2, 3, 4, 6]),
        ("empty_rows", None): (Severity.INFORMATION, [5]),
    }


def test_table_without_rows_and_short_rows():
    assert general("a,b\n", None, None)["no_data_rows"].severity is Severity.ERROR
    assert general("a,b\n1,2\n3\n", None, None)["short_rows"].rows == [3]


def test_repeated_measurements_are_not_duplicates():
    content = "id,when,h\nP1,2026-01-01,5\nP1,2026-01-02,5\nP1,2026-01-03,5\n"
    assert general(content, ID, TIME, VARIABLE) == {}
    # Without times it is unknown, so it is only information.
    content = "id,h\nP1,5\nP1,6\nP2,5\n"
    assert general(content, ID, VARIABLE)["repeated_ids"].severity is Severity.INFORMATION


def test_duplicate_rows_and_conflicting_records():
    content = (
        "id,when,h\nP1,2026-01-01,5\nP2,2026-01-01,5\nP1,2026-01-01,5\n"
        "P2,2026-01-01,9\n"
    )
    found = general(content, ID, TIME, VARIABLE)
    assert found["duplicate_rows"].severity is Severity.WARNING
    assert found["duplicate_rows"].rows == [2, 4]
    assert found["duplicate_rows"].evidence["first_groups"] == [[2, 4]]
    # Same sample and time, but a different value. P1 is not reported twice.
    assert found["repeated_id_and_time"].rows == [3, 5]

    only_values = general("h\n5\n5\n", VARIABLE)
    assert only_values["duplicate_rows"].severity is Severity.INFORMATION


def test_wrong_types_keep_the_original_value():
    values = ["1", "2", "3", "4", "5", "6", "7", "12 cm", '"1,5"', "N/A", ""]
    content = "h,id\n" + "".join(f"{value},P{i}\n" for i, value in enumerate(values))
    found = general(content, VARIABLE, ID)
    assert found["invalid_number"].severity is Severity.ERROR
    assert found["invalid_number"].examples == [{"row": 9, "value": "12 cm"}]
    assert found["unclear_number"].examples == [{"row": 10, "value": "1,5"}]
    # A code for missing data is neither an error nor silently blank.
    assert found["missing_value_code"].severity is Severity.WARNING
    assert found["missing_value_code"].rows == [11]
    assert found["missing_values"].rows == [12]


def test_dates():
    found = general("when\n2026-01-01\n2026-02-30\n03/25/2026\n25/03/2026\n", TIME)
    assert found["invalid_date"].rows == [3]
    assert found["mixed_date_order"].severity is Severity.WARNING
    assert found["inconsistent_date_format"].severity is Severity.INFORMATION
    assert general("when\n03/04/2026\n", TIME)["ambiguous_date"].rows == [2]
    assert general("when\nDay 1\nDay 2\n", TIME)["times_not_dates"].rows == [2, 3]


def test_unconfirmed_columns_are_checked_for_mixed_types():
    found = general("a\n1\n2\n3\nx\n", None)
    assert found["mixed_types"].rows == [5]
    assert general("a\nred\nblue\n7\n", None) == {}


def test_excel_formula_without_result():
    workbook = Workbook()
    for row in (["h"], [1], ["=A2*2"]):
        workbook.active.append(row)
    buffer = io.BytesIO()
    workbook.save(buffer)
    found = general(buffer.getvalue(), VARIABLE, file_type="xlsx")
    assert found["formula_without_result"].rows == [3]


def test_outliers_are_signals_and_only_for_suitable_columns():
    values = [10, 11, 12, 13, 14, 10, 11, 12, 13, 14, 500]
    content = "h,code\n" + "".join(f"{v},{v}\n" for v in values)
    [outlier] = [
        f
        for f in run_general_checks(build(content, VARIABLE, ID))[0]
        if f.issue_type == "statistical_outlier"
    ]
    assert outlier.column.position == 1  # never the ID column
    assert outlier.severity is Severity.WARNING
    assert (outlier.rows, outlier.examples[0]["value"]) == ([12], "500")
    assert "not proof" in outlier.description
    assert outlier.evidence["upper_limit"] == 17.25  # 13.5 + 1.5 * 2.5

    general(content, None, None)
    assert "confirmed" in general.results["statistical_anomalies"]
    general("h\n1\n2\n900\n", VARIABLE)
    assert "too few" in general.results["statistical_anomalies"]


def test_inconsistent_and_similar_labels():
    labels = ["Control", "Control", "control ", "Treatment", "Treatment", "Treatmnet"]
    content = "g,n\n" + "".join(f"{label},{i}\n" for i, label in enumerate(labels))
    found = general(content, GROUP, None)
    assert found["inconsistent_labels"].rows == [4]
    assert found["inconsistent_labels"].evidence["variants"] == [
        {"Control": 2, "control ": 1}
    ]
    assert found["similar_labels"].rows == [7]
    assert found["similar_labels"].evidence["labels"] == ["Treatment", "Treatmnet"]


def test_different_labels_are_not_called_similar():
    labels = ["Treated", "Untreated", "Group 1", "Group 2", "Dose 10 mg", "Dose 20 mg"]
    assert general("g\n" + "\n".join(labels) + "\n", GROUP) == {}


def test_units():
    assert equivalent("cm", "centimetres")
    assert equivalent("ul", "µL")
    assert not equivalent("mM", "MM")
    assert not equivalent("mg", "g")
    assert possible_conversion("mm", "cm") == "1 mm = 0.1 cm"
    assert possible_conversion("cm", "kg") is None


# Runs


HEADER = "Plant ID,Treatment,Date,Height (cm)\n"
COLUMNS = [
    {"position": 1, "role": "sample_id"},
    {"position": 2, "role": "group"},
    {"position": 3, "role": "timestamp"},
    {"position": 4, "role": "variable", "variable": "Height", "unit": "cm"},
]
HEIGHT = ("variable", {"name": "Height", "unit": "cm"})
GOOD = (
    HEADER + "P1,Control,2026-01-01,5\nP1,Control,2026-01-02,6\n"
    "P2,Light,2026-01-01,5\nP2,Light,2026-01-02,7\n"
)


@pytest.fixture
def check(lab):  # noqa: F811
    """Validate a CSV against the given requirements."""
    experiment = lab.client.get(f"{lab.base}/experiments").json()["experiments"][0]["id"]
    methodology = f"{lab.base}/experiments/{experiment}/methodology"

    def activate(*requirements):
        draft = lab.client.post(f"{methodology}/versions").json()
        url = f"{methodology}/versions/{draft['version']}"
        for old in draft["requirements"]:
            lab.client.delete(f"{url}/requirements/{old['id']}")
        for kind, value in requirements:
            body = {"kind": kind, "value": value}
            response = lab.client.post(f"{url}/requirements", json=body)
            assert response.status_code == 201, response.text
        assert lab.client.post(f"{url}/activate").status_code == 200
        return draft["version"]

    def run(dataset_id):
        response = lab.client.post(f"{lab.base}/datasets/{dataset_id}/validation-runs")
        assert response.status_code == 201, response.text
        return response.json()

    def issues(run_id, **params):
        url = f"{lab.base}/validation-runs/{run_id}/issues"
        return lab.client.get(url, params=params).json()["issues"]

    def check(content, *requirements, columns=COLUMNS):
        """Return the methodology issues by type."""
        version = activate(*requirements)
        dataset_id = lab.register(content.encode())
        assert lab.save(dataset_id, columns, version).status_code == 200
        result = run(dataset_id)
        assert result["status"] == "completed", result
        check.run = result
        return {
            issue["issue_type"]: issue
            for issue in issues(result["id"], limit=200)
            if issue["source_engine"] == "methodology"
        }

    check.activate, check.start, check.issues = activate, run, issues
    check.methodology = methodology
    return check


def test_dataset_that_follows_the_methodology(check):
    found = check(
        GOOD,
        HEIGHT,
        ("sample_size", {"count": 2}),
        ("sample_size", {"count": 1, "group": "control"}),
        ("group", {"name": "Control"}),
        ("group", {"name": "light"}),
        ("measurement_interval", {"every": 1, "unit": "day"}),
        ("duration", {"amount": 1, "unit": "day"}),
        ("expected_range", {"variable": "Height", "min": 5, "max": 7, "unit": "cm"}),
        columns=COLUMNS,
    )
    # Only the light group's size is missing, which is no contradiction.
    assert found == {}
    assert check.run["totals"] == {"error": 0, "warning": 0, "information": 0}
    not_run = [c["check"] for c in check.run["checks"] if not c["ran"]]
    assert not_run == ["statistical_anomalies"]


def test_sample_size_counts_samples_not_rows(check):
    found = check(GOOD, HEIGHT, ("sample_size", {"count": 4}))
    issue = found["sample_size_mismatch"]
    assert issue["severity"] == "error"
    assert (issue["evidence"]["expected"], issue["evidence"]["found"]) == (4, 2)
    assert issue["methodology_version"] == 1
    assert issue["requirement"]["value"] == {"count": 4, "group": None}

    # A missing ID makes the count uncertain, so it is not a confident failure.
    found = check(GOOD + ",Light,2026-01-01,5\n", HEIGHT, ("sample_size", {"count": 4}))
    assert found["sample_size_mismatch"]["severity"] == "warning"
    found = check(GOOD, HEIGHT, ("sample_size", {"count": 1}))
    assert found["sample_size_mismatch"]["severity"] == "warning"


def test_group_sizes_that_contradict_the_total(check):
    found = check(
        GOOD,
        ("group", {"name": "Control"}),
        ("sample_size", {"count": 2}),
        ("sample_size", {"count": 1, "group": "Control"}),
        HEIGHT,
    )
    assert found["conflicting_requirements"]["evidence"] == {
        "total": 2, "sum_of_groups": 1,
    }  # fmt: skip


def test_required_variables(check):
    width = ("variable", {"name": "Width"})
    optional = ("variable", {"name": "Colour", "required": False})
    found = check(GOOD, HEIGHT, width, optional)
    assert found["required_variable_missing"]["severity"] == "error"
    assert "Colour" not in str(found)

    # While a column is still undecided, it could be the missing variable.
    found = check(GOOD, HEIGHT, width, columns=COLUMNS[1:])
    assert found["required_variable_not_confirmed"]["severity"] == "warning"
    assert "required_variable_missing" not in found


@pytest.mark.parametrize(
    "unit, issue_type, severity, conversion",
    [
        ("mm", "unit_mismatch", "error", "1 cm = 10 mm"),
        ("kg", "unit_mismatch", "error", None),
        ("centimetre", "unit_written_differently", "information", None),
    ],
)
def test_units_are_reported_but_never_converted(
    check, unit, issue_type, severity, conversion
):
    found = check(GOOD, ("variable", {"name": "Height", "unit": unit}))
    issue = found[issue_type]
    assert issue["severity"] == severity
    assert issue["evidence"].get("possible_conversion") == conversion


def test_groups(check):
    found = check(GOOD, HEIGHT, *(("group", {"name": n}) for n in ("Control", "Dark")))
    # "Light" is unknown, so "Dark" may only be written differently.
    assert found["expected_group_missing"]["severity"] == "warning"
    assert found["unrecognised_group"]["rows"] == [4, 5]
    assert found["unrecognised_group"]["examples"][0] == {"row": 4, "value": "Light"}

    names = ("Control", "Light", "Dark")
    found = check(GOOD, HEIGHT, *(("group", {"name": n}) for n in names))
    assert found["expected_group_missing"]["severity"] == "error"
    assert "unrecognised_group" not in found


def interval(every, unit, **more):
    return "measurement_interval", {"every": every, "unit": unit, **more}


def series(*times, sample="P1"):
    return HEADER + "".join(f"{sample},Control,{time},5\n" for time in times)


@pytest.mark.parametrize(
    "times, requirement, severity, rows",
    [
        # With clock times and a tolerance, the rule is exact.
        (["2026-01-01 08:00", "2026-01-02 09:00"], interval(24, "hour", tolerance=1), None, []),
        (["2026-01-01 08:00", "2026-01-02 09:01"], interval(24, "hour", tolerance=1), "error", [3]),
        (["2026-01-01 08:00", "2026-01-02 06:59"], interval(24, "hour", tolerance=1), "error", [3]),
        # Without a tolerance, it is for the researcher to judge.
        (["2026-01-01 08:00", "2026-01-02 08:10"], interval(24, "hour"), "warning", [3]),
        (["2026-01-01 08:00", "2026-01-02 17:00"], interval(1, "day"), None, []),
        (["2026-01-01", "2026-01-02", "2026-01-04"], interval(1, "day"), "warning", [4]),
        # Dates alone cannot prove 24 hours, but two days apart is certainly more.
        (["2026-01-01", "2026-01-02"], interval(24, "hour"), None, []),
        (["2026-01-01", "2026-01-03"], interval(24, "hour"), "warning", [3]),
        # Calendar months, including month ends. Rows need not be in order.
        (["2026-03-31", "2026-01-31", "2026-02-28"], interval(1, "month"), None, []),
        (["2026-01-10", "2026-02-10", "2026-04-10"], interval(1, "month"), "warning", [4]),
    ],
)  # fmt: skip
def test_measurement_frequency(check, times, requirement, severity, rows):
    found = check(series(*times), HEIGHT, requirement)
    issue = found.get("measurement_interval_mismatch")
    assert (issue and issue["severity"], issue["rows"] if issue else []) == (severity, rows)


def test_interval_is_checked_per_sample_and_variable(check):
    content = (
        "Plant ID,Date,Height,Width\n"
        "P1,2026-01-01,5,1\nP2,2026-01-05,5,1\nP1,2026-01-02,,1\nP1,2026-01-03,5,1\n"
    )
    columns = [
        {"position": 1, "role": "sample_id"},
        {"position": 2, "role": "timestamp"},
        {"position": 3, "role": "variable", "variable": "Height"},
        {"position": 4, "role": "variable", "variable": "Width"},
    ]
    found = check(
        content,
        ("variable", {"name": "Height"}),
        ("variable", {"name": "Width"}),
        interval(1, "day"),
        interval(2, "day", variable="width"),
        columns=columns,
    )
    # Height was blank on 2 January; Width has its own interval of two days.
    issues = [
        (i["evidence"]["variable"], i["rows"], i["examples"][0]["value"])
        for i in check.issues(check.run["id"])
        if i["issue_type"] == "measurement_interval_mismatch"
    ]
    assert sorted(issues) == [("Height", [5], "2 days"), ("Width", [4, 5], "1 day")]
    assert "requirement_not_checked" not in found


def test_unreadable_value_still_counts_as_a_measurement(check):
    times = [f"2026-01-0{day}" for day in (1, 2, 3, 6)]
    content = series(*times).removesuffix("5\n") + "x\n"
    found = check(content, HEIGHT, interval(1, "day"))
    assert found["measurement_interval_mismatch"]["rows"] == [5]


def test_unclear_times_are_reported_as_not_checked(check):
    found = check(series("Day 1", "Day 2"), HEIGHT, interval(1, "day"))
    assert found["requirement_not_checked"]["severity"] == "warning"
    found = check(series("2026-01-01", "2026-01-02"), HEIGHT, interval(6, "hour"))
    assert "no clock time" in found["requirement_not_checked"]["description"]
    found = check(series("2026-01-01"), HEIGHT, interval(1, "day"))
    assert "two dated" in found["requirement_not_checked"]["description"]


@pytest.mark.parametrize(
    "times, issue_type",
    [
        (["2026-01-01", "2026-01-28"], None),  # 28 days, counting both ends
        (["2026-01-01", "2026-01-22"], "duration_shorter"),
        (["2026-01-01", "2026-02-20"], "duration_longer"),
    ],
)
def test_duration_is_never_a_confident_failure(check, times, issue_type):
    duration = ("duration", {"amount": 4, "unit": "week"})
    found = check(series(*times), HEIGHT, duration)
    assert list(found) == ([issue_type] if issue_type else [])
    if issue_type:
        assert found[issue_type]["severity"] == "warning"

    # Four weekly measurements cover only three weeks.
    if issue_type == "duration_shorter":
        weekly = series("2026-01-01", "2026-01-08", "2026-01-15", "2026-01-22")
        assert check(weekly, HEIGHT, duration, interval(1, "week")) == {}


def test_expected_range(check):
    limits = ("expected_range", {"variable": "height", "max": 6, "unit": "cm"})
    issue = check(GOOD, HEIGHT, limits)["outside_expected_range"]
    assert (issue["severity"], issue["rows"]) == ("error", [5])
    assert issue["examples"] == [{"row": 5, "value": "7"}]
    assert issue["requirement"]["kind"] == "expected_range"

    in_mm = ("expected_range", {"variable": "Height", "max": 6, "unit": "mm"})
    found = check(GOOD, HEIGHT, in_mm)
    assert "outside_expected_range" not in found
    assert found["requirement_not_checked"]["evidence"]["possible_conversion"] == (
        "1 cm = 10 mm"
    )


def test_missing_mappings_are_not_failures(check):
    found = check(
        GOOD,
        HEIGHT,
        ("sample_size", {"count": 99}),
        ("group", {"name": "Dark"}),
        ("duration", {"amount": 9, "unit": "week"}),
        interval(1, "hour"),
        ("expected_range", {"variable": "Height", "max": 1}),
        columns=[],
    )
    assert set(found) == {"requirement_not_checked", "required_variable_not_confirmed"}
    assert check.run["totals"]["error"] == 0


def test_only_verified_requirements_of_the_active_version_count(check, lab):  # noqa: F811
    version = check.activate(HEIGHT)
    draft = lab.client.post(f"{check.methodology}/versions").json()["version"]
    url = f"{check.methodology}/versions/{draft}/requirements"
    lab.client.post(url, json={"kind": "sample_size", "value": {"count": 99}})
    plan = lab.env.upload(("p.txt", b"Plan", "text/plain")).json()["accepted"][0]["id"]
    rejected = lab.client.post(
        url,
        json={
            "kind": "group",
            "value": {"name": "Dark"},
            "origin": "extracted",
            "source_file_id": plan,
        },
    ).json()
    dataset_id = lab.register(GOOD.encode())
    lab.save(dataset_id, COLUMNS, version)
    # The draft does not count yet.
    first = check.start(dataset_id)
    assert (first["methodology_version"], check.issues(first["id"])) == (1, [])

    lab.client.post(f"{url}/{rejected['id']}/review", json={"decision": "rejected"})
    lab.client.post(f"{check.methodology}/versions/{draft}/activate")
    second = check.start(dataset_id)
    types = [issue["issue_type"] for issue in check.issues(second["id"])]
    assert (second["methodology_version"], types) == (2, ["sample_size_mismatch"])

    # The earlier report still says what it was based on.
    same = lab.client.get(f"{lab.base}/validation-runs/{first['id']}").json()
    assert same == first


def test_outdated_column_decision_is_not_used(check, lab):  # noqa: F811
    version = check.activate(HEIGHT)
    dataset_id = lab.register(GOOD.encode())
    lab.save(dataset_id, COLUMNS, version)
    check.activate(("variable", {"name": "Height", "unit": "mm"}))
    run = check.start(dataset_id)
    types = {issue["issue_type"] for issue in check.issues(run["id"])}
    assert "required_variable_not_confirmed" in types
    assert "unit_mismatch" not in types
    assert [c["position"] for c in run["column_mapping"]] == [1, 2, 3]


def test_registration_starts_an_automatic_run(lab):  # noqa: F811
    dataset_id = lab.register(b"a,b\n1,\n2,x\n")
    url = f"{lab.base}/datasets/{dataset_id}/validation-runs"
    body = lab.client.get(url).json()
    assert body["total"] == 1
    [run] = body["runs"]
    assert (run["trigger"], run["status"]) == ("automatic", "completed")
    assert (run["methodology_version"], run["started_by"]) == (None, "alice")
    assert run["totals"] == {"error": 0, "warning": 0, "information": 1}
    methodology = [c for c in run["checks"] if c["source_engine"] == "methodology"]
    assert len(methodology) == 6
    assert not any(c["ran"] for c in methodology)


def test_rerun_keeps_earlier_runs_and_the_original(check, lab):  # noqa: F811
    content = GOOD + "P3,Dark,oops,x\n"
    check(content, HEIGHT, ("sample_size", {"count": 9}))
    first = check.run
    before = check.issues(first["id"])
    second = check.start(first["dataset_id"])

    assert second["id"] != first["id"]
    assert second["trigger"] == "manual"
    assert second["totals"] == first["totals"]
    assert check.issues(first["id"]) == before
    url = f"{lab.base}/datasets/{first['dataset_id']}/validation-runs"
    runs = lab.client.get(url).json()
    assert [run["id"] for run in runs["runs"]][:2] == [second["id"], first["id"]]
    assert runs["total"] == 3  # with the automatic one

    [stored] = lab.env.stored_files()
    assert stored.read_bytes() == content.encode()
    [record] = lab.env.records()
    assert record.sha256 == hashlib.sha256(content.encode()).hexdigest()


def test_issue_order_totals_and_all_rows(check, lab):  # noqa: F811
    rows = "".join(f"P{i},,2026-01-01,{'x' if i % 2 else i}\n" for i in range(400))
    check(HEADER + "P1,Control,2026-01-01,1\n" + rows + ",,,3\n" * 3, HEIGHT)
    run = check.run
    issues = check.issues(run["id"], limit=200)
    severities = [issue["severity"] for issue in issues]
    order = ["error", "warning", "information"]
    assert severities == sorted(severities, key=order.index)
    assert run["totals"] == {name: severities.count(name) for name in order}
    assert [issue["position"] for issue in issues] == list(range(1, len(issues) + 1))
    assert check.issues(run["id"], limit=1, offset=1) == issues[1:2]

    [blank] = [i for i in issues if (i["issue_type"], i["column_position"]) == ("missing_values", 2)]
    assert (blank["row_count"], len(blank["rows"])) == (403, 100)
    url = f"{lab.base}/validation-runs/{run['id']}/issues/{blank['id']}"
    full = lab.client.get(url).json()
    assert full["rows"] == list(range(3, 406))
    assert full | {"rows": []} == blank | {"rows": []}


@pytest.mark.parametrize("known", [True, False])
def test_failed_run_is_recorded_without_details(lab, monkeypatch, known):  # noqa: F811
    dataset_id = lab.register(GOOD.encode())
    if known:
        [stored] = lab.env.stored_files()
        stored.chmod(0o600)  # this test's own temporary copy
        stored.unlink()
    else:

        def crash(*_args):
            raise RuntimeError("secret value")

        monkeypatch.setattr(service_module, "run_methodology_checks", crash)
    url = f"{lab.base}/datasets/{dataset_id}/validation-runs"
    run = lab.client.post(url).json()
    assert run["status"] == "failed"
    assert run["error"]["code"] == ("file_unreadable" if known else "validation_failed")
    assert "secret" not in str(run)
    assert run["finished_at"] is not None
    issues = lab.client.get(f"{lab.base}/validation-runs/{run['id']}/issues").json()
    assert issues == {"issues": [], "total": 0}


def test_failed_automatic_run_does_not_stop_registration(lab, monkeypatch):  # noqa: F811
    def crash(*_args, **_kwargs):
        raise RuntimeError

    monkeypatch.setattr(PreparationService, "build", crash)
    dataset_id = lab.register(GOOD.encode())
    runs = lab.client.get(f"{lab.base}/datasets/{dataset_id}/validation-runs").json()
    assert [run["status"] for run in runs["runs"]] == ["failed"]


def test_access_and_isolation(check, lab, other_project):  # noqa: F811
    check(GOOD, HEIGHT, ("sample_size", {"count": 9}))
    run, dataset_id = check.run["id"], check.run["dataset_id"]
    issue = check.issues(run)[0]["id"]
    paths = {
        f"validation-runs/{run}": "validation_run_not_found",
        f"validation-runs/{run}/issues": "validation_run_not_found",
        f"validation-runs/{run}/issues/{issue}": "validation_run_not_found",
        f"datasets/{dataset_id}/validation-runs": "dataset_not_found",
    }
    other = f"/api/projects/{other_project}"
    mallory = {"X-User-Id": "mallory"}
    for path, code in paths.items():
        assert_error(lab.client.get(f"{other}/{path}"), 404, code)
        assert lab.client.get(f"{lab.base}/{path}", headers=mallory).status_code == 403
    start = f"datasets/{dataset_id}/validation-runs"
    assert_error(lab.client.post(f"{other}/{start}"), 404, "dataset_not_found")
    response = lab.client.post(f"{lab.base}/{start}", headers=mallory)
    assert response.status_code == 403

    second = check.start(dataset_id)["id"]  # an issue belongs to one run only
    url = f"{lab.base}/validation-runs/{second}/issues"
    assert_error(lab.client.get(f"{url}/{issue}"), 404, "issue_not_found")
    assert_error(lab.client.get(f"{url}/{uuid.uuid4()}"), 404, "issue_not_found")


def test_values_are_never_logged(check, caplog):
    caplog.set_level(logging.DEBUG, logger="app")
    check(GOOD + "Secretplant,Hidden,oops,private\n", HEIGHT)
    assert "Validation run" in caplog.text
    for value in ("Secretplant", "Hidden", "private", "Height"):
        assert value not in caplog.text
