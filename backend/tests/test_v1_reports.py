"""PDF reports under /api/v1. Explanations come from a simulated Claude API."""

import hashlib
import io
import re

import pytest
from pypdf import PdfReader
from sqlalchemy import select, update
from test_explanations import explain_issue
from test_v1_datasets import at_once
from test_v1_documents import BOB, TIME
from test_v1_explanations import NOTES, Explaining, claude, ids  # noqa: F401

from app.database.models import DatasetRun, Report, RunStatus
from app.reports import service
from app.reports.content import MAX_ROWS
from app.reports.pdf import render_pdf


class Reporting(Explaining):
    def generate_report(self, type="validation", run="VR-0001", status=202, **options):
        url = f"{self.project}/validation-runs/{run}/reports"
        return self.call("POST", url, status, json={"type": type}, **options)

    def report(self, report="RP-0001", status=200, **options):
        return self.call("GET", f"{self.project}/reports/{report}", status, **options)

    def reports(self):
        return self.call("GET", f"{self.project}/reports")

    def pdf(self, report="RP-0001", **options):
        url = f"/api/v1{self.project}/reports/{report}/pdf"
        return self.env.client.get(url, **options)

    def written(self, *args, **options):
        report = self.generate_report(*args, **options)
        self.work()
        return self.report(report["id"])


@pytest.fixture
def lab(env):
    return Reporting(env)


def text_of(pdf):
    """In one line, because the PDF breaks lines wherever they are full."""
    pages = PdfReader(io.BytesIO(pdf)).pages
    text = " ".join(" ".join(page.extract_text() for page in pages).split())
    return re.sub(r" TruSample RP-\d+ v\d+ Page \d+ of \d+", "", text)


def titles(report, level=1):
    return [s["title"] for s in report["sections"] if s["level"] == level]


def section(report, title):
    return next(s for s in report["sections"] if s["title"] == title)


def facts(report, title):
    return {f["label"]: f["value"] for f in section(report, title)["facts"]}


def test_from_the_request_to_the_pdf(lab, ids):  # noqa: F811
    run = lab.run("VR-0001")
    lab.review(ids[0], "action_required")
    queued = lab.generate_report()
    assert TIME.fullmatch(queued["requestedAt"])
    assert queued == {
        "id": "RP-0001", "projectId": run["projectId"],
        "name": "Validation Report: Yield v1", "type": "validation", "version": 1,
        "runId": "VR-0001", "dataset": run["dataset"],
        "methodology": run["methodology"], "status": "generating",
        "requestedAt": queued["requestedAt"], "completedAt": None,
        "failureReason": None, "sizeBytes": None,
    }  # fmt: skip
    # Nothing to read or download yet.
    assert lab.report() == queued | {"summary": "", "sections": []}
    refused = lab.pdf()
    assert refused.status_code == 409
    assert refused.json() == {
        "code": "invalid", "message": "This report is not ready to download.",
    }  # fmt: skip
    assert "report_generated" not in dict(lab.activity())

    lab.work()
    ready = lab.report()
    pdf = lab.pdf()
    [listed] = lab.reports()
    assert TIME.fullmatch(ready["completedAt"])
    assert listed == queued | {
        "status": "ready", "completedAt": ready["completedAt"],
        "sizeBytes": len(pdf.content),
    }  # fmt: skip
    assert {key: ready[key] for key in listed} == listed
    assert ready["summary"] == (
        "5 findings: 3 errors, 0 warnings, 2 information, 0 needs review. "
        "4 not reviewed yet."
    )
    assert lab.activity()[0] == (
        "report_generated", "Validation Report: Yield v1 (RP-0001)",
    )  # fmt: skip
    assert pdf.content.startswith(b"%PDF-")
    assert pdf.headers["content-disposition"] == (
        "attachment; filename*=UTF-8''VR-0001-validation-report-v1.pdf"
    )
    assert pdf.headers["x-content-type-options"] == "nosniff"


def test_a_validation_report_repeats_the_records(lab, ids):  # noqa: F811
    lab.review(ids[4], "reviewed")
    results = lab.run("VR-0001", "/results")
    report = lab.written()
    assert titles(report) == [
        "About this report", "Dataset", "Validation run", "Findings by severity",
        "Validation findings",
    ]  # fmt: skip
    assert facts(report, "About this report") | {"Requested": ""} == {
        "Report": "RP-0001, version 1", "Requested": "", "Project": "Plants",
        "Research category": "Other", "Experiment": "Field trial",
        "AI explanations": "Not included",
    }  # fmt: skip
    dataset = facts(report, "Dataset")
    assert dataset["Dataset"] == "Yield v1"
    assert dataset["File"] == "yield.csv, 116 B"
    assert dataset["Contents"] == "5 rows, 4 columns"
    assert re.fullmatch(r"\d+ [A-Z][a-z]{2} \d{4}, \d\d:\d\d UTC", dataset["Uploaded"])
    run = facts(report, "Validation run")
    assert run["Run"] == "VR-0001"
    assert (run["Validation type"], run["Methodology"]) == ("Both", "plan.txt v1")
    assert run["Checks"].startswith("Missing data, Duplicate records, ")
    assert "moisture_pct is Moisture" in run["Column mapping"]
    assert facts(report, "Findings by severity") == {
        "Errors": "3", "Warnings": "0", "Information": "2", "Needs review": "0",
    }  # fmt: skip

    assert titles(report, 2) == [f["title"] for f in results["findings"]]
    finding = results["findings"][4]
    described = section(report, finding["title"])
    assert described["paragraphs"] == [finding["description"]]
    assert described["facts"] == [
        {"label": "Finding ID", "value": ids[4]},
        {"label": "Severity", "value": "Error"},
        {
            "label": "Source",
            "value": "Methodology Reference Validation, Expected ranges",
        },
        {"label": "Affected column", "value": "moisture_pct"},
        {"label": "Affected rows", "value": "4"},  # as numbered in the file
        *finding["evidence"],
        {"label": "Detection rule", "value": finding["rule"]},
        {
            "label": "Verified requirement",
            "value": "Moisture between 10% and 20% (added by the researcher)",
        },
        {"label": "Researcher review", "value": "Reviewed"},
    ]

    # The PDF says the same as the preview.
    text = text_of(lab.pdf().content)
    for part in report["sections"]:
        assert part["title"] in text
        for paragraph in part["paragraphs"]:
            assert paragraph in text
        for fact in part["facts"]:
            assert f"{fact['label']} {fact['value']}" in text


def test_a_run_without_findings_or_methodology(lab):
    lab.finished(
        lab.dataset(b"plot,height_cm\nP1,1\nP2,2\n"), "general", ["range_logic"]
    )
    report = lab.written()
    assert report["methodology"] is None
    assert facts(report, "Validation run")["Methodology"] == "Not used"
    assert "Column mapping" not in facts(report, "Validation run")
    [text] = section(report, "Validation findings")["paragraphs"]
    assert "does not prove that the data is correct" in text
    assert report["summary"].startswith("0 findings: 0 errors")


def test_explanations_in_reports(lab, claude, ids):  # noqa: F811
    for type in ("explanations", "combined"):
        error = lab.generate_report(type, status=422)
        assert error == {
            "code": "invalid", "message": "This run has no AI explanations to include.",
        }  # fmt: skip

    lab.explained(ids[:1])
    claude.write = lambda content: [
        explain_issue(i, explanation="Another view.") for i in content["issues"]
    ]
    newest = lab.explained(ids[:1])["explanations"][0]["versions"][0]
    lab.feedback(newest["id"], "investigate", "Ask the field team")

    report = lab.written("explanations")
    assert report["name"] == "AI Explanation Report: Yield v1"
    assert report["summary"].endswith("1 of 5 findings has an AI explanation.")
    assert titles(report)[-2:] == ["AI explanations", "Research evidence"]
    assert "Validation findings" not in titles(report)
    [title] = titles(report, 2)  # findings without an explanation are left out
    explained = facts(report, title)
    assert explained["Finding ID"] == ids[0]
    assert explained["Severity from Python"] == "Error"
    assert explained["Explanation"].startswith("Version 2, ")
    assert explained["Written by"] == "claude-opus-5-6"
    assert explained["Researcher feedback"] == (
        "Needs further investigation: Ask the field team"
    )
    assert section(report, "What was detected?")["paragraphs"] == ["Another view."]
    assert (
        section(report, "Possible causes (not confirmed)")["items"] == newest["causes"]
    )
    assert section(report, "Evidence and limitations")["items"] == newest["limitations"]
    assert section(report, "Research evidence")["paragraphs"] == [
        "No relevant passages were found in the Research Set."
    ]
    text = text_of(lab.pdf().content)
    assert "Another view." in text
    assert "The check found something" not in text  # version 1

    combined = lab.written("combined")
    assert (combined["id"], combined["version"]) == ("RP-0002", 1)
    assert {"Validation findings", "AI explanations"} < set(titles(combined))
    assert len(titles(combined, 2)) == 6
    # Without AI text, even though there is some now.
    assert "AI explanations" not in titles(lab.written())


def test_the_research_behind_an_explanation_is_listed_once(lab, claude, ids):  # noqa: F811
    lab.context("notes.txt", NOTES)
    lab.prepare(lab.ref)
    lab.finished(lab.ref, "methodology", ["expected_ranges"])
    claude.write = lambda content: [
        explain_issue(issue, source_ids=issue["background_research"])
        for issue in content["issues"]
    ]
    lab.url = lambda run="VR-0002": Reporting.url(lab, run)
    [explained] = lab.explained(["VR-0002-F01"])["explanations"]
    [passage] = explained["versions"][0]["passages"]
    report = lab.written("combined", "VR-0002")
    place = f"notes.txt v1, {passage['source']}"
    assert titles(report, 2).count(place) == 1
    assert section(report, place)["paragraphs"] == [passage["text"]]
    assert facts(report, place) == {
        "Source type": "Additional Research Context & Research Data"
    }
    limits = section(report, "Evidence and limitations")["items"]
    assert limits[-1] == f"Source: {place}"


def test_a_report_never_changes(lab, claude, ids):  # noqa: F811
    lab.explained(ids[:1])
    before, pdf = lab.written("combined"), lab.pdf().content

    for finding in ids:
        lab.review(finding, "not_applicable")
    lab.explained(ids)
    lab.call("PUT", lab.project, json={
        "status": "active", "name": "Renamed", "description": "", "category": "Other",
    })  # fmt: skip
    assert lab.report() == before
    assert lab.pdf().content == pdf

    again = lab.written("combined")
    assert (again["id"], again["version"]) == ("RP-0002", 2)
    assert again["summary"].endswith(
        "0 not reviewed yet. 5 of 5 findings have an AI explanation."
    )
    assert facts(again, "About this report")["Project"] == "Renamed"
    assert [r["id"] for r in lab.reports()] == ["RP-0002", "RP-0001"]
    assert lab.report() == before


def test_what_is_saved_counts_and_not_what_happens_before_printing(lab, ids):  # noqa: F811
    lab.generate_report()
    lab.review(ids[0], "action_required")
    lab.work()
    assert "Action required" not in text_of(lab.pdf().content)
    assert lab.report()["summary"].endswith("5 not reviewed yet.")


def test_a_run_must_be_completed(lab):
    message = "Reports are available once a run completes."
    ref = lab.dataset(b"a,b\n1,2\n")
    lab.start(ref, "general", ["missing_data"])
    assert lab.generate_report(status=422)["message"] == message
    with lab.sessions() as session:
        session.execute(update(DatasetRun).values(status=RunStatus.FAILED))
        session.commit()
    assert lab.generate_report(status=422)["message"] == message
    assert lab.count(Report) == 0


def test_versions_count_per_run_and_type(lab, claude, ids):  # noqa: F811
    lab.explained(ids[:1])
    lab.finished(lab.ref, "general", ["missing_data"])
    wanted = [
        ("validation", "VR-0001"), ("validation", "VR-0001"), ("combined", "VR-0001"),
        ("validation", "VR-0002"),
    ]  # fmt: skip
    versions = [lab.written(*each)["version"] for each in wanted]
    assert versions == [1, 2, 1, 1]
    assert [r["id"] for r in lab.reports()] == [f"RP-000{n}" for n in (4, 3, 2, 1)]


def test_the_same_report_is_written_once_at_a_time(lab, claude, ids):  # noqa: F811
    lab.explained(ids[:1])
    url = f"/api/v1{lab.project}/validation-runs/VR-0001/reports"
    body = {"type": "validation"}
    responses = at_once(4, lambda: lab.env.client.post(url, json=body))
    assert sorted(r.status_code for r in responses) == [202, 409, 409, 409]
    error = lab.generate_report(status=409)
    assert error == {
        "code": "invalid", "message": "This report is already being generated.",
    }  # fmt: skip
    lab.generate_report("combined")  # another type is another report
    lab.work()
    assert [r["status"] for r in lab.reports()] == ["ready", "ready"]


def test_simultaneous_reports_get_different_ids(lab, ids):  # noqa: F811
    for _ in range(3):
        lab.finished(lab.ref, "general", ["missing_data"])
    runs = iter([f"VR-000{n}" for n in (1, 2, 3, 4)])
    base = f"/api/v1{lab.project}/validation-runs"
    body = {"type": "validation"}
    responses = at_once(
        4, lambda: lab.env.client.post(f"{base}/{next(runs)}/reports", json=body)
    )
    assert [r.status_code for r in responses] == [202] * 4
    assert {r.json()["id"] for r in responses} == {f"RP-000{n}" for n in (1, 2, 3, 4)}


def test_a_failure_is_kept_and_a_new_version_can_follow(lab, ids, monkeypatch):  # noqa: F811
    def fail(*_):
        raise RuntimeError("secret detail")

    with monkeypatch.context() as patch:
        patch.setattr(service, "render_pdf", fail)
        failed = lab.written()
    assert failed["status"] == "failed"
    assert failed["failureReason"] == "The PDF could not be created."
    assert (failed["completedAt"], failed["sizeBytes"]) == (None, None)
    assert (failed["summary"], failed["sections"]) == ("", [])
    assert lab.pdf().status_code == 409
    assert "report_generated" not in dict(lab.activity())

    assert lab.written()["version"] == 2
    assert [r["status"] for r in lab.reports()] == ["ready", "failed"]


def stored_reports(lab):
    return sorted(lab.env.settings.storage_dir.rglob("reports/*.pdf"))


def test_an_interrupted_attempt_leaves_one_report(lab, ids, monkeypatch):  # noqa: F811
    lab.generate_report()
    with lab.sessions() as session:
        report_id = session.scalar(select(Report.id))
    storage = lab.env.app.state.storage

    def stop(*_, **__):
        raise KeyboardInterrupt

    with monkeypatch.context() as patch, lab.sessions() as session:
        patch.setattr(service, "record_activity", stop)
        with pytest.raises(KeyboardInterrupt):
            service.ReportWriter(session, storage).process(report_id)
    assert stored_reports(lab) == []
    assert lab.report()["status"] == "generating"

    lab.work()
    before = lab.report(), lab.pdf().content
    with lab.sessions() as session:  # doing it twice is harmless
        service.ReportWriter(session, storage).process(report_id)
        service.ReportWriter(session, storage).mark_failed(report_id)
        session.commit()
    assert (lab.report(), lab.pdf().content) == before
    assert len(stored_reports(lab)) == 1
    assert [type for type, _ in lab.activity()].count("report_generated") == 1


def test_a_missing_file_is_reported(lab, ids):  # noqa: F811
    lab.written()
    [path] = stored_reports(lab)
    path.chmod(0o600)
    path.unlink()
    response = lab.pdf()
    assert response.status_code == 404
    assert response.json()["message"] == "The file of this report could not be found."


def test_reports_are_private_to_their_project(lab, ids, other_project):  # noqa: F811
    lab.written()
    for user in (BOB, {"X-User-Id": "alice"}):
        if user is not BOB:
            lab.project = f"/projects/{other_project}"
            assert lab.reports() == []
        for error in (
            lab.report(status=404, headers=user),
            lab.pdf(headers=user).json(),
            lab.generate_report(status=404, headers=user),
        ):
            assert error["code"] == "not_found"


def test_ids_and_types_that_do_not_exist(lab, ids):  # noqa: F811
    lab.written()
    for unknown in ("RP-0002", "RP-1", "RP-00001", "rp-0001", "VR-0001", "RP-٠٠٠١"):
        assert lab.report(unknown, 404) == {
            "code": "not_found", "message": "This report does not exist.",
        }  # fmt: skip
        assert lab.pdf(unknown).status_code == 404
    assert lab.generate_report(run="VR-0009", status=404)["code"] == "not_found"
    assert lab.generate_report("summary", status=422)["code"] == "invalid"


def test_the_file_is_kept_with_the_originals(lab, ids):  # noqa: F811
    lab.written()
    [path] = stored_reports(lab)
    digest = hashlib.sha256(path.read_bytes()).hexdigest()
    assert digest == hashlib.sha256(lab.pdf().content).hexdigest()
    assert str(path).count(lab.project.split("/")[-1]) == 1


def test_very_long_row_lists_are_shortened(lab):
    content = "plot,height_cm\n" + "P1,1\n" * (MAX_ROWS + 20)
    lab.finished(lab.dataset(content.encode()), "general", ["duplicate_records"])
    [finding] = lab.run("VR-0001", "/results")["findings"]
    report = lab.written()
    rows = facts(report, finding["title"])["Affected rows"]
    more = len(finding["rows"]) - MAX_ROWS
    assert more > 0
    assert rows.endswith(f" and {more:,} more, listed in TruSample")
    assert rows.split(" and ")[0].count(",") == MAX_ROWS - 1
    assert rows.split(" and ")[0] in text_of(lab.pdf().content)


# The PDF itself


def test_text_is_never_treated_as_markup():
    text = "Rate <b>x</b> &amp; a < b > c </para> <img src='file:///x'/> 100 %s"
    pdf = render_pdf(text, "Footer", [
        {"level": 1, "title": text, "paragraphs": [text], "items": [text],
         "facts": [{"label": "<b>Label</b>", "value": text}]},
    ])  # fmt: skip
    found = text_of(pdf)
    assert found.count(text) == 5
    assert "<b>Label</b>" in found


def test_scientific_symbols_are_printed():
    text = "µmol m⁻² s⁻¹ CO₂ ≥ 5 °C ± 2 × 10⁶ Δ α β χ² → é ü ß – “x”"
    pdf = render_pdf("T", "F", [{"level": 1, "title": "S", "paragraphs": [text]}])
    found = text_of(pdf)
    assert "?" not in found
    for part in ("≥ 5 °C ± 2 × 10", "α β χ", "→ é ü ß – “x”", "CO2"):
        assert part in found
    assert "not available" not in found


def test_a_character_without_a_glyph_is_pointed_out():
    part = {"level": 1, "title": "S", "paragraphs": ["中文 name"]}
    found = text_of(render_pdf("T", "F", [part]))
    assert "?? name" in found
    assert "The preview in TruSample shows them." in found


def test_long_reports_have_numbered_pages():
    word = "x" * 3000
    parts = [
        {"level": 2, "title": f"Part {n}", "paragraphs": ["Some words. " * 60]}
        for n in range(40)
    ]
    parts.append({"level": 3, "title": "Word", "paragraphs": [word, "", "\x00\x07ok"]})
    pdf = render_pdf("Title", "TruSample RP-0001 v1", parts)
    pages = PdfReader(io.BytesIO(pdf)).pages
    assert len(pages) > 5
    for number, page in enumerate(pages, start=1):
        text = page.extract_text()
        assert f"Page {number} of {len(pages)}" in text
        assert "TruSample RP-0001 v1" in text
    assert text_of(pdf).replace(" ", "").count("x") >= 3000
