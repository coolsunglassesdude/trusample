"""Validation runs, findings and reviews, as the frontend asks for them."""

import hashlib

import pytest
from test_datasets import make_xlsx
from test_v1_datasets import at_once
from test_v1_documents import BOB, TIME
from test_v1_research_sets import Context

from app.checks import service
from app.database.models import (
    DatasetRun,
    FindingReview,
    Job,
    JobStatus,
    RunFinding,
    utc_now,
)

# P2 has no yield, P3 is far too moist, and P4 is there twice.
TRIAL = (
    b"plot,rate_kg_ha,grain_yield_t_ha,moisture_pct\n"
    b"P1,0,4.1,14\n"
    b"P2,60,NA,14.2\n"
    b"P3,0,4.3,31.5\n"
    b"P4,60,4.4,14.1\n"
    b"P4,60,4.4,14.1\n"
)
VARIABLES = "Plot, rate, grain yield and moisture"
REQUIREMENTS = [
    ("sample_size", "4 plots"),
    ("expected_ranges", "Moisture between 10% and 20%"),
]
GENERAL = [
    "missing_data", "duplicate_records", "types_formats", "range_logic",
    "statistical_anomalies", "data_consistency",
]  # fmt: skip
COVERED = ["sample_size", "required_variables", "expected_ranges"]


class Runs(Context):
    def plan(self, requirements=REQUIREMENTS, variables=VARIABLES, name="plan.txt"):
        """A verified methodology document."""
        document = self.processed(name, b"Wheat grows.")
        for kind, statement in [("required_variables", variables), *requirements]:
            self.add(document, kind, statement)
        return self.on(document, "POST", "/verify")["id"]

    def ready(self, content=TRIAL, **options):
        """A dataset whose columns are confirmed for the newest methodology."""
        ref = self.dataset(content, **options)
        self.confirm(ref)
        return ref

    def setup(self, ref, methodology=None, status=200):
        params = {"methodologyId": methodology} if methodology else {}
        return self.of(ref, "/validation-setup", status, params=params)

    def start(
        self, ref, type="both", checks=None, methodology=None, status=201, **options
    ):
        body = {
            "datasetId": ref["datasetId"],
            "version": ref["version"],
            "methodologyId": methodology,
            "type": type,
            "checks": GENERAL + COVERED if checks is None else checks,
        }
        url = f"{self.project}/validation-runs"
        return self.call("POST", url, status, json=body, **options)

    def run(self, run, path="", status=200, **options):
        run_id = run if isinstance(run, str) else run["id"]
        url = f"{self.project}/validation-runs/{run_id}{path}"
        return self.call("GET", url, status, **options)

    def finished(self, ref, *args, **options):
        """Start a run, do the work and return the results."""
        run = self.start(ref, *args, **options)
        self.work()
        return self.run(run, "/results")

    def affected(self, finding, status=200, **options):
        finding_id = finding if isinstance(finding, str) else finding["id"]
        url = f"{self.project}/findings/{finding_id}/rows"
        return self.call("GET", url, status, **options)

    def review(self, finding, value, status=200, **options):
        finding_id = finding if isinstance(finding, str) else finding["id"]
        url = f"{self.project}/findings/{finding_id}/review"
        return self.call("PUT", url, status, json={"status": value}, **options)

    def runs(self):
        return self.call("GET", f"{self.project}/validation-runs")


@pytest.fixture
def lab(env):
    return Runs(env)


def titles(results, *severities):
    return [
        f["title"]
        for f in results["findings"]
        if not severities or f["severity"] in severities
    ]


def states(run):
    return {check["check"]: check["status"] for check in run["checks"]}


def counts(error=0, warning=0, information=0, needs_review=0):
    return {
        "error": error, "warning": warning, "information": information,
        "needs_review": needs_review,
    }  # fmt: skip


# Setup


def test_the_setup_says_what_can_be_checked(lab):
    plan = lab.plan()
    ref = lab.dataset(TRIAL)
    setup = lab.setup(ref)
    assert setup == {
        "dataset": lab.of(ref)["dataset"],
        "methodologies": [setup["methodology"]],
        "methodology": {
            "documentId": plan, "filename": "plan.txt", "version": 1, "verified": True,
        },
        "unverifiedMethodology": None,
        "mappings": lab.of(ref)["mappings"],
        "coveredRequirements": COVERED,
        "blocked": {
            "general": None,
            "methodology": "4 column mappings still need your decision.",
        },
    }  # fmt: skip
    for column in ("plot", "rate_kg_ha", "grain_yield_t_ha"):
        lab.set(ref, column, None)
    assert lab.setup(ref)["blocked"]["methodology"] == (
        "1 column mapping still needs your decision."
    )
    lab.set(ref, "moisture_pct", None)
    assert lab.setup(ref)["blocked"]["methodology"] == (
        "Map at least one column to the methodology first."
    )
    lab.set(ref, "moisture_pct", "Moisture")
    assert lab.setup(ref)["blocked"] == {"general": None, "methodology": None}


def test_rejected_requirements_are_not_covered(lab):
    document = lab.processed("plan.txt", b"The sample size is 12 plots.")
    [suggested] = document["requirements"]
    lab.decide(document, suggested, "rejected")
    lab.add(document, "required_variables", "Plot")
    lab.on(document, "POST", "/verify")
    ref = lab.ready()
    assert lab.setup(ref)["coveredRequirements"] == ["required_variables"]
    results = lab.finished(ref, "methodology", ["sample_size", "required_variables"])
    assert list(states(results["run"])) == ["required_variables"]


def test_what_blocks_a_run(lab):
    ref = lab.register(content=TRIAL)
    waiting = "This dataset is still being processed."
    assert lab.setup(ref)["blocked"] == {"general": waiting, "methodology": waiting}
    assert lab.start(ref, status=422) == {"code": "invalid", "message": waiting}
    lab.work()
    reason = "No verified methodology applies to this experiment."
    assert lab.setup(ref)["blocked"] == {"general": None, "methodology": reason}
    assert lab.start(ref, status=422)["message"] == reason
    assert lab.start(ref, "methodology", status=422)["message"] == reason

    failed = lab.register(name="Failed", content=b"a,b\n", filename="b.csv")
    lab.work()
    error = lab.of(failed)["inspectionError"]
    assert lab.setup(failed)["blocked"] == {"general": error, "methodology": error}
    assert lab.start(failed, "general", status=422)["message"] == error
    assert lab.count(DatasetRun) == 0


def test_a_run_needs_a_check_that_applies(lab):
    lab.plan()
    ref = lab.ready()
    message = "Turn on at least one check."
    for type, checks in (
        ("both", []),
        ("general", COVERED),
        ("methodology", GENERAL),
        ("methodology", ["measurement_units"]),  # the methodology says nothing about it
    ):
        assert lab.start(ref, type, checks, status=422)["message"] == message
    assert lab.start(ref, checks=["spelling"], status=422)["code"] == "invalid"
    assert lab.start(ref, "everything", status=422)["code"] == "invalid"
    assert lab.count(DatasetRun) == lab.count(RunFinding) == 0


# Running


def test_a_run_from_start_to_finish(lab):
    plan = lab.plan()
    ref = lab.ready()
    started = lab.start(ref)
    methodology = {
        "documentId": plan, "filename": "plan.txt", "version": 1, "verified": True,
    }  # fmt: skip
    summary = {
        "id": "VR-0001", "projectId": str(lab.env.project_id),
        "projectName": started["projectName"], "experimentId": lab.experiment_id,
        "dataset": {k: ref[k] for k in ("datasetId", "name", "version")},
        "methodology": methodology, "status": "queued",
        "startedAt": started["startedAt"], "findingCounts": None,
    }  # fmt: skip
    assert TIME.fullmatch(started["startedAt"])
    assert started == summary | {
        "type": "both", "completedAt": None, "failureReason": None,
        "checks": [
            {
                "check": check, "engine": "general" if check in GENERAL else "methodology",
                "status": "waiting", "findingCounts": None,
            }
            for check in GENERAL + COVERED
        ],
        "mappings": [
            {"column": "plot", "variable": "Plot"},
            {"column": "rate_kg_ha", "variable": "Rate"},
            {"column": "grain_yield_t_ha", "variable": "Grain yield"},
            {"column": "moisture_pct", "variable": "Moisture"},
        ],
    }  # fmt: skip
    assert lab.runs() == [summary]
    assert lab.run(started) == started
    assert lab.run(started, "/results")["findings"] == []

    lab.work()
    results = lab.run(started, "/results")
    run = results["run"]
    assert results["experimentName"] == "Field trial"
    assert run == lab.run(started)
    assert run["status"] == "completed"
    assert TIME.fullmatch(run["completedAt"])
    assert set(states(run).values()) == {"completed"}
    assert [(f["severity"], f["title"], f["rows"]) for f in results["findings"]] == [
        ("error", "Grain yield is missing in 1 row", [3]),
        ("error", "One row is repeated exactly", [5, 6]),
        ("information", "4 unique plots found, as required", []),
        ("information", "All 4 required variables have a column", []),
        ("error", "One moisture value is outside the verified range", [4]),
    ]
    assert run["findingCounts"] == counts(error=3, information=2)
    by_check = {c["check"]: c["findingCounts"] for c in run["checks"]}
    assert by_check["missing_data"] == counts(error=1)
    assert by_check["types_formats"] == counts()
    assert lab.activity()[0] == ("validation_completed", "VR-0001")


def test_a_finding_holds_its_rule_evidence_and_requirement(lab):
    plan = lab.plan()
    results = lab.finished(lab.ready())
    missing, *_, moist = results["findings"]
    assert missing == {
        "id": "VR-0001-F01", "runId": "VR-0001", "check": "missing_data",
        "engine": "general", "severity": "error",
        "title": "Grain yield is missing in 1 row",
        "description": "1 row of 5 has no value for grain_yield_t_ha.",
        "column": "grain_yield_t_ha", "rows": [3],
        "evidence": missing["evidence"],
        "rule": "Flags cells that are blank or hold NA, N/A, NaN or null. More than 5% of "
        "a column is an error, otherwise a warning.",
        "requirement": None, "reviewStatus": "not_reviewed",
    }  # fmt: skip
    assert missing["evidence"][0] == {
        "label": "Missing values",
        "value": "1 of 5 (20.0%)",
    }
    assert "Suggested correction" in [item["label"] for item in missing["evidence"]]
    assert moist["id"] == "VR-0001-F05"
    assert moist["engine"] == "methodology"
    assert moist["rule"] == "Compares the dataset with a requirement you verified."
    assert moist["requirement"] == {
        "statement": "Moisture between 10% and 20%", "source": None,
        "methodology": {
            "documentId": plan, "filename": "plan.txt", "version": 1, "verified": True,
        },
    }  # fmt: skip


def test_only_the_chosen_checks_run_and_in_a_fixed_order(lab):
    lab.plan()
    ref = lab.ready()
    chosen = ["expected_ranges", "duplicate_records", "missing_data", "missing_data"]
    results = lab.finished(ref, checks=chosen)
    assert list(states(results["run"])) == [
        "missing_data", "duplicate_records", "expected_ranges",
    ]  # fmt: skip
    assert {f["check"] for f in results["findings"]} == set(chosen)


def test_general_validation_needs_no_methodology(lab):
    ref = lab.dataset(TRIAL)
    run = lab.finished(ref, "general")["run"]
    assert (run["methodology"], run["mappings"], run["type"]) == (None, [], "general")
    assert list(states(run)) == GENERAL

    lab.plan()  # it is left out even if there is one, and undecided columns don't matter
    run = lab.finished(ref, "general")["run"]
    assert (run["methodology"], run["mappings"]) == (None, [])


def test_the_chosen_methodology_is_used(lab):
    first = lab.plan([("sample_size", "9 plots")], name="first.txt")
    lab.plan(name="second.txt")
    ref = lab.dataset(TRIAL)
    lab.confirm(ref, methodology=first)
    results = lab.finished(ref, "methodology", methodology=first)
    assert results["run"]["methodology"]["documentId"] == first
    assert "Only 4 of 9 required plot values found" in titles(results)


def test_methodology_that_does_not_apply_is_refused(lab):
    lab.plan()
    other = lab.experiment("Another trial")["id"]
    document = lab.processed("other.txt", b"Oats.", experimentId=other)
    lab.add(document, "required_variables", "Plot")
    ref = lab.ready()
    # Not verified, and then for another experiment.
    assert lab.start(ref, methodology=document["id"], status=422)["code"] == "invalid"
    lab.on(document, "POST", "/verify")
    assert lab.start(ref, methodology=document["id"], status=422)["code"] == "invalid"
    assert lab.count(DatasetRun) == 0


def test_later_mapping_changes_leave_a_run_alone(lab):
    lab.plan()
    ref = lab.ready()
    run = lab.start(ref)
    lab.set(ref, "moisture_pct", None)  # before the work has begun
    lab.work()
    results = lab.run(run, "/results")
    assert {"column": "moisture_pct", "variable": "Moisture"} in results["run"][
        "mappings"
    ]
    assert "One moisture value is outside the verified range" in titles(results)

    newer = lab.finished(ref)
    assert "No column is mapped to Moisture" in titles(newer, "error")
    assert "The expected ranges for moisture could not be checked" in titles(
        newer, "needs_review"
    )
    assert lab.run(run, "/results") == results
    assert [r["id"] for r in lab.runs()] == ["VR-0002", "VR-0001"]


def test_each_version_is_validated_by_itself(lab):
    lab.plan()
    ref = lab.ready()
    first = lab.finished(ref)
    second = lab.add_version(ref, TRIAL.replace(b"NA", b"4.2"))
    lab.work()
    assert "4 column mappings" in lab.setup(second)["blocked"]["methodology"]
    newer = lab.finished(second, "general")
    assert newer["run"]["dataset"]["version"] == 2
    assert "Grain yield is missing in 1 row" not in titles(newer)
    assert lab.run(first["run"], "/results") == first


def test_the_original_file_is_never_changed(lab):
    lab.plan()
    ref = lab.ready()
    before = {
        path: hashlib.sha256(path.read_bytes()).digest()
        for path in lab.env.stored_files()
        if path.is_file()
    }
    [finding, *_] = lab.finished(ref)["findings"]
    lab.affected(finding)
    lab.review(finding, "reviewed")
    after = {
        path: hashlib.sha256(path.read_bytes()).digest()
        for path in lab.env.stored_files()
        if path.is_file()
    }
    assert after == before
    assert lab.original(ref).content == TRIAL


# One run at a time


def test_a_version_has_one_run_at_a_time(lab):
    lab.plan()
    ref = lab.ready()
    lab.start(ref)
    message = "This dataset version is already being validated."
    assert lab.start(ref, status=409) == {"code": "invalid", "message": message}
    other = lab.dataset(TRIAL, name="Other")  # also finishes the run
    assert lab.start(ref)["id"] == "VR-0002"
    assert lab.start(other, "general")["id"] == "VR-0003"


def test_starting_twice_at_the_same_time(lab):
    ref = lab.dataset(TRIAL)
    body = {
        "datasetId": ref["datasetId"], "version": 1, "methodologyId": None,
        "type": "general", "checks": GENERAL,
    }  # fmt: skip
    url = f"/api/v1{lab.project}/validation-runs"
    responses = at_once(4, lambda: lab.env.client.post(url, json=body))
    assert sorted(r.status_code for r in responses) == [201, 409, 409, 409]
    assert lab.count(DatasetRun) == 1


def test_numbers_are_different_for_simultaneous_runs(lab):
    refs = [lab.dataset(TRIAL, name=f"D{n}") for n in range(4)]
    waiting = iter(refs)
    started = at_once(4, lambda: lab.start(next(waiting), "general"))
    assert sorted(run["id"] for run in started) == [f"VR-000{n}" for n in range(1, 5)]


def test_a_taken_number_is_tried_again(lab, monkeypatch):
    """Such as two runs of different projects in PostgreSQL."""
    ref = lab.dataset(TRIAL)
    lab.finished(ref, "general")
    original = service.DatasetRunService._add
    calls = []

    def clash_once(self, *args):
        run = original(self, *args)
        calls.append(run)
        if len(calls) == 1:
            run.number = 1
        return run

    monkeypatch.setattr(service.DatasetRunService, "_add", clash_once)
    assert lab.start(ref, "general")["id"] == "VR-0002"
    assert (len(calls), lab.count(DatasetRun)) == (2, 2)


# Progress, failure and interruption


def test_progress_is_visible_while_running(lab, monkeypatch):
    lab.plan()
    ref = lab.ready()
    run = lab.start(ref)
    seen = []
    original = service.general.run_check

    def look(name, table):
        seen.append(lab.run(run))
        return original(name, table)

    monkeypatch.setattr(service.general, "run_check", look)
    lab.work()
    assert [r["status"] for r in seen] == ["running"] * 6
    assert list(states(seen[1]).values())[:3] == ["completed", "running", "waiting"]
    assert seen[1]["checks"][0]["findingCounts"] == counts(error=1)
    assert seen[1]["checks"][1]["findingCounts"] is None
    assert seen[1]["findingCounts"] is None  # not before all checks are done


def test_a_failed_run_has_a_reason_and_no_findings(lab, monkeypatch):
    lab.plan()
    ref = lab.ready()
    run = lab.start(ref)

    def broken(*_):
        raise RuntimeError("secret value 4.1")

    monkeypatch.setattr(service.methodology, "check_requirement", broken)
    lab.work()
    results = lab.run(run, "/results")
    details = results["run"]
    assert (details["status"], results["findings"]) == ("failed", [])
    assert details["failureReason"] == "This could not be completed. Try again."
    assert set(states(details).values()) == {"not_completed"}
    assert details["findingCounts"] is None
    assert all(check["findingCounts"] is None for check in details["checks"])
    assert lab.activity()[0] == ("validation_failed", "VR-0001")
    assert lab.count(RunFinding) == 0
    assert lab.affected("VR-0001-F01", 404)["message"] == "This finding does not exist."

    monkeypatch.undo()
    assert lab.finished(ref)["run"]["status"] == "completed"


def test_a_run_fails_if_the_data_is_gone(lab):
    ref = lab.dataset(TRIAL)
    run = lab.start(ref, "general")
    for path in lab.env.stored_files():
        path.chmod(0o666)
        path.unlink()
    lab.work()
    details = lab.run(run)
    assert details["status"] == "failed"
    # A job looks for the original, and then the dataset says why.
    assert details["failureReason"].startswith("This dataset is being prepared")
    run = lab.start(ref, "general")
    lab.work()
    assert lab.run(run)["failureReason"] == (
        "The file could not be read. It may be damaged."
    )


def test_an_interrupted_run_is_done_again_and_only_once(lab, monkeypatch):
    ref = lab.dataset(TRIAL)
    run = lab.start(ref, "general")
    original = service.general.run_check

    class Stopped(BaseException):
        """As if the server had stopped."""

    def stop(name, table):
        if name == "range_logic":
            raise Stopped
        return original(name, table)

    monkeypatch.setattr(service.general, "run_check", stop)
    with pytest.raises(Stopped):
        lab.work()
    monkeypatch.undo()
    assert lab.run(run)["status"] == "running"
    with lab.sessions() as session:
        job = session.query(Job).filter_by(status=JobStatus.RUNNING).one()
        job.lease_expires_at = utc_now().replace(year=2000)
        session.commit()
    lab.work()
    results = lab.run(run, "/results")
    assert results["run"]["status"] == "completed"
    assert len(results["findings"]) == 2 == lab.count(RunFinding)

    # A finished run is never done again.
    with lab.sessions() as session:
        job = session.query(Job).filter_by(kind=service.VALIDATE_DATASET).one()
        lab.env.app.state.jobs.kinds[job.kind].run(session, job.payload)
    assert lab.run(run, "/results") == results
    assert lab.activity().count(("validation_completed", "VR-0001")) == 1


# Affected rows


def test_affected_rows_have_the_numbers_of_the_file(lab):
    ref = lab.dataset(b"plot,h\nP1,5\n\nP2, NA \nP3,\n")
    [finding] = lab.finished(ref, "general")["findings"]
    assert finding["rows"] == [4, 5]
    assert lab.affected(finding) == {
        "columns": ["plot", "h"],
        "rows": [
            {"number": 4, "values": ["P2", " NA "]},
            {"number": 5, "values": ["P3", None]},
        ],
    }


def test_affected_rows_of_a_workbook(lab):
    rows = [[None, None], ["plot", "h"], ["P1", 5], [None, None], ["P2", None]]
    ref = lab.dataset(make_xlsx(Trial=rows), filename="trial.xlsx")
    [finding] = lab.finished(ref, "general")["findings"]
    assert finding["rows"] == [5]
    assert lab.affected(finding)["rows"] == [{"number": 5, "values": ["P2", None]}]


def test_a_finding_without_rows_shows_only_the_columns(lab):
    lab.plan()
    results = lab.finished(lab.ready())
    size = next(f for f in results["findings"] if f["check"] == "sample_size")
    assert lab.affected(size) == {
        "columns": ["plot", "rate_kg_ha", "grain_yield_t_ha", "moisture_pct"], "rows": [],
    }  # fmt: skip


# Reviews


def test_a_review_never_changes_the_finding(lab):
    ref = lab.dataset(TRIAL)
    before = lab.finished(ref, "general")
    first, second = before["findings"]
    results = lab.review(first, "action_required")
    assert results["findings"] == [first | {"reviewStatus": "action_required"}, second]
    assert results["run"] == before["run"]
    for status in ("reviewed", "not_applicable", "not_reviewed"):
        results = lab.review(first, status)
        assert results["findings"][0]["reviewStatus"] == status
    assert lab.run(before["run"], "/results") == results == before
    assert lab.count(FindingReview) == 1
    assert lab.review(first, "ignored", 422)["code"] == "invalid"


def test_open_findings_follow_the_reviews(lab):
    lab.plan()
    ref = lab.ready()
    results = lab.finished(ref)

    def open_findings():
        issues = lab.call("GET", "/dashboard")["statistics"]["issuesRequiringReview"]
        assert lab.overview()["statistics"]["openFindings"] == issues
        return issues

    assert open_findings() == 3  # information never counts
    errors = [f for f in results["findings"] if f["severity"] == "error"]
    lab.review(errors[0], "reviewed")
    lab.review(errors[1], "not_applicable")
    lab.review(errors[2], "action_required")
    met = next(f for f in results["findings"] if f["severity"] == "information")
    lab.review(met, "reviewed")
    assert open_findings() == 1
    lab.start(ref)
    assert open_findings() == 1  # still the latest completed run
    lab.work()
    assert open_findings() == 3


# Elsewhere in the project


def test_runs_appear_in_the_overviews(lab):
    plan = lab.plan()
    ref = lab.ready()
    lab.finished(ref)
    lab.start(ref, "general")
    listed = lab.runs()
    overview = lab.overview()
    assert (
        overview["recentRuns"] == listed == lab.call("GET", "/dashboard")["recentRuns"]
    )
    assert [r["status"] for r in listed] == ["queued", "completed"]
    assert listed[1]["methodology"]["documentId"] == plan
    assert overview["statistics"]["validationRuns"] == 2
    [experiment] = overview["experiments"]
    assert experiment["latestRunStatus"] == "queued"


def test_a_document_that_runs_refer_to_is_kept(lab):
    plan = {"id": lab.plan()}
    ref = lab.ready()
    assert lab.on(plan)["runCount"] == 0
    lab.start(ref)
    assert lab.on(plan)["runCount"] == 1
    error = lab.on(plan, "DELETE", status=409)
    assert error == {
        "code": "invalid", "message": "Validation runs refer to this document.",
    }  # fmt: skip
    lab.work()
    lab.finished(ref)
    assert {d["filename"]: d["runCount"] for d in lab.list()} == {"plan.txt": 2}


def test_the_methodology_of_the_latest_run_is_preselected(lab):
    first = lab.plan(name="first.txt")
    newest = lab.plan(name="second.txt")
    ref = lab.dataset(TRIAL)
    assert lab.setup(ref)["methodology"]["documentId"] == newest
    lab.confirm(ref, methodology=first)
    lab.finished(ref, methodology=first)
    version = lab.add_version(ref, TRIAL)
    lab.work()
    # Nothing was decided for the new version, but the dataset was checked with it.
    assert lab.setup(version)["methodology"]["documentId"] == first
    assert lab.of(version)["methodology"]["documentId"] == first


def test_related_research_is_shown_but_changes_nothing(lab):
    values = b"plot,chlorophyll\n" + b"".join(
        b"P%d,%d\n" % (n, n) for n in range(1, 12)
    )
    ref = lab.dataset(values + b"P12,500\n")
    [plain] = lab.finished(ref, "general")["findings"]
    note = b"Results\n\nChlorophyll rises quickly after rain.\n"
    lab.context("notes.txt", note)
    [unprepared] = lab.finished(ref, "general")["findings"]
    assert unprepared["evidence"] == plain["evidence"]
    lab.prepare(ref)
    [found] = lab.finished(ref, "general")["findings"]
    *same, related = found["evidence"]
    assert same == plain["evidence"]
    assert related["label"] == "Related research context"
    assert related["value"].startswith("notes.txt v1, ")
    for key in ("severity", "title", "description", "rows", "rule"):
        assert found[key] == plain[key]


# Access


def test_what_does_not_exist(lab):
    ref = lab.dataset(TRIAL)
    run = lab.finished(ref, "general")["run"]
    assert lab.start(ref | {"version": 9}, status=404)["message"] == (
        "This dataset version does not exist."
    )
    for version in (0, 10**30):
        lab.start(ref | {"version": version}, status=422)
    for run_id in ("VR-0002", "VR-1", "VR-00001", "vr-0001", "1", "VR-٠٠٠١"):
        error = lab.run(run_id, status=404)
        assert error == {
            "code": "not_found", "message": "This validation run does not exist.",
        }  # fmt: skip
        lab.run(run_id, "/results", 404)
    for finding in (
        "VR-0001-F99",
        "VR-0001-F1",
        "VR-0001-F001",
        "VR-0002-F01",
        "F01",
        "x",
    ):
        assert lab.affected(finding, 404)["message"] == "This finding does not exist."
        assert lab.review(finding, "reviewed", 404)["code"] == "not_found"
    assert run["id"] == "VR-0001"


def test_runs_are_private_to_their_project(lab):
    ref = lab.dataset(TRIAL)
    results = lab.finished(ref, "general")
    lab.run("VR-0001", status=404, headers=BOB)
    lab.run("VR-0001", "/results", 404, headers=BOB)
    lab.affected("VR-0001-F01", 404, headers=BOB)
    lab.review("VR-0001-F01", "reviewed", 404, headers=BOB)
    lab.start(ref, "general", status=404, headers=BOB)

    # The same researcher, but another project.
    body = {"name": "Other", "description": "", "category": "Other", "status": "active"}
    other = lab.call("POST", "/projects", 201, json=body)["id"]
    own, lab.project = lab.project, f"/projects/{other}"
    assert lab.runs() == []
    lab.run("VR-0001", status=404)
    lab.affected("VR-0001-F01", 404)
    lab.review("VR-0001-F01", "reviewed", 404)
    lab.start(ref, "general", status=404)
    lab.project = own
    assert lab.run("VR-0001", "/results") == results


def test_logs_do_not_reveal_values_or_names(lab, caplog):
    caplog.set_level("DEBUG", "app")
    lab.plan()
    ref = lab.ready()
    finding = lab.finished(ref)["findings"][0]
    lab.affected(finding)
    lab.review(finding, "reviewed")
    assert "Validation run completed" in caplog.text
    for secret in ("grain", "Moisture", "31.5", "P4", "plan.txt", "Yield", "repeated"):
        assert secret not in caplog.text
