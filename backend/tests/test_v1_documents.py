"""Project Brain documents and requirements, as the frontend asks for them."""

import re
import threading
import uuid

import pytest
from conftest import CSV
from sqlalchemy import select
from sqlalchemy.orm import Session
from test_documents import IMAGE, make_pdf

from app.database.models import (
    Document,
    DocumentPassage,
    DocumentRequirement,
    DocumentStatus,
    Job,
    ProjectFile,
    utc_now,
)
from app.documents.service import DocumentService
from app.ingestion.service import IngestionService
from app.ingestion.storage import LocalOriginalStorage
from app.jobs.worker import MAX_ATTEMPTS, JobWorker

BOB = {"X-User-Id": "bob"}
TIME = re.compile(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d\.\d{3}Z")
PLAN = (
    b"Methods\nA total of 60 plants were used. Plant height (cm) was measured every 2 "
    b"weeks.\nThe experiment lasted 12 weeks.\n"
)
SUGGESTED = [
    ("sample_size", "Sample size of 60"),
    ("required_variables", "Plant height"),
    ("measurement_frequency", "Plant height every 2 weeks"),
    ("experiment_duration", "12 weeks"),
    ("measurement_units", "Plant height in cm"),
]


class Brain:
    """The documents of one project."""

    def __init__(self, env):
        self.env = env
        self.project = f"/projects/{env.project_id}"
        self.sessions = env.app.state.session_factory
        self.worker = JobWorker(self.sessions, env.app.state.jobs)

    def call(self, method, path, status=200, **options):
        response = self.env.client.request(method, f"/api/v1{path}", **options)
        assert response.status_code == status, response.text
        return response.json() if response.content else None

    def on(self, document, method="GET", path="", status=200, **options):
        url = f"{self.project}/documents/{document['id']}{path}"
        return self.call(method, url, status, **options)

    def list(self):
        return self.call("GET", f"{self.project}/documents")

    def upload(self, name="plan.txt", content=PLAN, status=201, mime=None, **data):
        return self.call(
            "POST",
            f"{self.project}/documents",
            status,
            files={"file": (name, content, mime) if mime else (name, content)},
            data={"category": "methodology", **data},
        )

    def work(self):
        while self.worker.run_next():
            pass

    def processed(self, *args, **options):
        document = self.upload(*args, **options)
        self.work()
        return self.on(document)

    def experiment(self, name="Field trial"):
        body = {"name": name, "description": ""}
        return self.call("POST", f"{self.project}/experiments", 201, json=body)

    def decide(self, document, requirement, decision, status=200):
        path = f"/requirements/{requirement['id']}"
        return self.on(document, "PUT", path, status, json={"decision": decision})

    def add(self, document, kind="sample_size", statement="24 plants", status=201):
        body = {"kind": kind, "statement": statement}
        return self.on(document, "POST", "/requirements", status, json=body)

    def verified(self, **options):
        document = self.processed(**options)
        for requirement in document["requirements"]:
            self.decide(document, requirement, "confirmed")
        return self.on(document, "POST", "/verify")

    def activity(self):
        items = self.call("GET", "/activity")["items"]
        return [(item["type"], item["subject"]) for item in items]

    def overview(self):
        return self.call("GET", f"{self.project}/overview")

    def count(self, model):
        with self.sessions() as session:
            return len(session.scalars(select(model)).all())


@pytest.fixture
def brain(env):
    return Brain(env)


# Uploading and processing


def test_a_methodology_document_is_stored_and_then_read(brain):
    uploaded = brain.upload()
    assert uploaded == {
        "id": uploaded["id"], "projectId": str(brain.env.project_id),
        "experimentId": None, "category": "methodology", "filename": "plan.txt",
        "version": 1, "sizeBytes": len(PLAN), "uploadedAt": uploaded["uploadedAt"],
        "status": "processing", "failureReason": None, "verified": False,
    }  # fmt: skip
    assert TIME.fullmatch(uploaded["uploadedAt"])
    summary = uploaded | {"experimentName": None, "runCount": 0}
    assert brain.list() == [summary]
    assert brain.on(uploaded) == summary | {"requirements": []}

    brain.work()
    details = brain.on(uploaded)
    requirements = details.pop("requirements")
    assert details == summary | {"status": "needs_review"}
    assert [(r["kind"], r["statement"]) for r in requirements] == SUGGESTED
    assert requirements[0] == {
        "id": requirements[0]["id"], "kind": "sample_size",
        "statement": "Sample size of 60", "source": "Methods", "decision": "pending",
    }  # fmt: skip
    assert brain.activity() == [("document_uploaded", "plan.txt")]


@pytest.mark.parametrize("name, content", [("notes.txt", PLAN), ("data.csv", CSV)])
def test_research_context_never_gives_requirements(brain, name, content):
    document = brain.processed(name, content, category="research_context")
    assert (document["status"], document["verified"]) == ("processed", None)
    assert document["requirements"] == []
    brain.add(document, status=409)
    brain.on(document, "POST", "/verify", 409)


def test_every_format(brain, xlsx_bytes):
    pdf = make_pdf([(50, 700, 12, "A total of 60 plants were used.")])
    document = brain.processed("plan.PDF", pdf)
    assert document["requirements"][0]["source"] == "Page 1"
    context = brain.processed("data.xlsx", xlsx_bytes, category="research_context")
    assert context["status"] == "processed"


def test_a_pdf_heading_is_not_part_of_a_requirement(brain):
    pdf = make_pdf([
        (50, 700, 14, "Measurements"),
        (50, 680, 10, "Plant height \\(cm\\) and leaf area were measured"),
        (50, 668, 10, "every 7 days."),
        (50, 640, 14, "Limits"),
        (50, 620, 10, "Plant height must be between 5 and 150 cm."),
    ])  # fmt: skip
    document = brain.processed("plan.pdf", pdf)
    assert [(r["statement"], r["source"]) for r in document["requirements"]] == [
        ("Plant height and leaf area", "Page 1, Measurements"),
        ("Plant height and leaf area every 7 days", "Page 1, Measurements"),
        ("Plant height in cm", "Page 1, Measurements"),
        ("Plant height between 5 and 150 cm", "Page 1, Limits"),
    ]


def test_a_document_without_requirements_can_still_be_reviewed(brain):
    document = brain.processed(content=b"Plants are green.")
    assert (document["status"], document["requirements"]) == ("needs_review", [])
    error = brain.on(document, "POST", "/verify", 409)
    assert error["message"] == "Confirm at least one requirement first."
    brain.add(document)
    assert brain.on(document, "POST", "/verify")["verified"] is True


@pytest.mark.parametrize(
    "name, content, reason",
    [
        ("scan.pdf", make_pdf([IMAGE]), "It is probably a scan"),
        ("empty.txt", b" \n ", "The document contains no text."),
        ("broken.pdf", b"%PDF-1.4 broken", ""),
    ],
)
def test_unreadable_documents_fail_with_a_reason(brain, name, content, reason):
    document = brain.processed(name, content)
    assert (document["status"], document["verified"]) == ("failed", False)
    assert document["failureReason"] and reason in document["failureReason"]
    brain.add(document, status=409)
    # It can be tried again, and it can be deleted.
    again = brain.on(document, "POST", "/reprocess")
    assert (again["status"], again["failureReason"]) == ("processing", None)
    brain.work()
    assert brain.on(document)["status"] == "failed"
    brain.on(document, "DELETE", status=204)


@pytest.mark.parametrize(
    "name, content, category, message",
    [
        ("data.csv", CSV, "methodology", "This file type is not supported. Use PDF, DOCX or TXT."),
        ("a.png", b"x", "research_context",
         "This file type is not supported. Use PDF, DOCX, TXT, CSV or XLSX."),
        (".txt", b"x", "methodology", "This file type is not supported. Use PDF, DOCX or TXT."),
        ("plan.txt", b"", "methodology", "The file is empty."),
        ("plan.pdf", b"not a pdf", "methodology", "The file is not a PDF."),
    ],
)  # fmt: skip
def test_refused_files_leave_nothing(brain, name, content, category, message):
    error = brain.upload(name, content, 422, category=category)
    assert error == {"code": "invalid", "message": message}
    assert brain.list() == brain.activity() == brain.env.stored_files() == []
    assert brain.count(Job) == 0


def test_the_size_limit_is_inclusive(make_env):
    brain = Brain(make_env(max_file_size_bytes=1024 * 1024))
    brain.upload(content=b"a" * 1024 * 1024)
    error = brain.upload(content=b"a" * (1024 * 1024 + 1), status=422)
    assert error["message"] == "The file is larger than the 1 MB limit."


def test_the_type_that_the_browser_guessed_is_ignored(brain):
    assert brain.processed(mime="application/x-unknown")["status"] == "needs_review"


def test_invalid_uploads(brain):
    assert brain.upload(status=422, category="other")["code"] == "invalid"
    assert brain.upload(status=422, experimentId="nonsense")["code"] == "invalid"
    error = brain.upload(status=404, experimentId=str(uuid.uuid4()))
    assert error["message"] == "This experiment does not exist."
    assert brain.upload(experimentId="")["experimentId"] is None
    assert len(brain.env.stored_files()) == 1


def test_an_experiment_of_another_project_is_refused(brain, other_project):
    body = {"name": "E", "description": ""}
    path = f"/projects/{other_project}/experiments"
    experiment = brain.call("POST", path, 201, json=body)
    assert brain.upload(status=404, experimentId=experiment["id"])["code"] == "not_found"


def test_versions(brain):
    experiment = brain.experiment()
    first = brain.upload()
    second = brain.upload("PLAN.txt", PLAN + b"More.")
    assert (first["version"], second["version"]) == (1, 2)
    # Another category, experiment or name is another document.
    others = [
        brain.upload(category="research_context"),
        brain.upload(experimentId=experiment["id"]),
        brain.upload("plan2.txt"),
    ]
    assert [document["version"] for document in others] == [1, 1, 1]
    listed = brain.list()
    assert [d["id"] for d in listed] == [
        d["id"] for d in [*reversed(others), second, first]
    ]
    assert listed[1]["experimentName"] == "Field trial"


def test_simultaneous_uploads_get_different_versions(brain):
    results = []
    barrier = threading.Barrier(4)

    def upload():
        barrier.wait()
        results.append(brain.upload())

    threads = [threading.Thread(target=upload) for _ in range(4)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert sorted(d["version"] for d in results) == [1, 2, 3, 4]
    assert brain.count(Document) == brain.count(Job) == 4
    assert len(brain.activity()) == len(brain.env.stored_files()) == 4


def test_an_upload_that_cannot_be_recorded_leaves_nothing(brain, monkeypatch):
    def fail(*_args, **_options):
        raise RuntimeError

    monkeypatch.setattr("app.documents.service.record_activity", fail)
    error = brain.upload(status=503)
    assert error == {"code": "unavailable", "message": "The file could not be recorded."}
    assert brain.list() == brain.env.stored_files() == []
    assert brain.count(ProjectFile) == brain.count(Job) == 0


# Failures in the background


def test_an_unexpected_failure_is_shown(brain, monkeypatch):
    def fail(*_):
        raise RuntimeError("secret")

    monkeypatch.setattr("app.documents.service.suggest_requirements", fail)
    document = brain.processed()
    assert document["status"] == "failed"
    assert document["failureReason"] == "This could not be completed. Try again."
    monkeypatch.undo()
    brain.on(document, "POST", "/reprocess")
    brain.work()
    assert brain.on(document)["status"] == "needs_review"


def test_processing_that_always_stops_the_server_is_given_up(brain):
    document = brain.upload()
    with brain.sessions() as session:
        session.scalars(select(Job)).one().attempts = MAX_ATTEMPTS
        session.commit()
    brain.work()
    assert brain.on(document)["failureReason"].startswith("The server stopped before")


def test_doing_a_job_twice_is_harmless(brain):
    document = brain.processed()
    state = brain.env.app.state
    with brain.sessions() as session:
        DocumentService(session, state.storage, state.settings, state.jobs).process(
            uuid.UUID(document["id"])
        )
    assert brain.on(document) == document


# Reprocessing


def test_reprocessing_keeps_decisions(brain, monkeypatch):
    document = brain.processed()
    size, variables, *_ = document["requirements"]
    brain.decide(document, size, "rejected")
    brain.decide(document, variables, "confirmed")
    added = brain.add(document, statement="Written by hand")["requirements"][-1]
    before = brain.on(document)["requirements"]

    assert brain.on(document, "POST", "/reprocess")["status"] == "processing"
    # Pressing it twice does not start it twice.
    brain.on(document, "POST", "/reprocess")
    assert brain.count(Job) == 2
    brain.add(document, status=409)
    brain.work()
    assert brain.on(document)["requirements"] == before

    # Better rules may find other things: only undecided suggestions are replaced.
    monkeypatch.setattr("app.documents.service.suggest_requirements", lambda _: [])
    brain.on(document, "POST", "/reprocess")
    brain.work()
    kept = brain.on(document)["requirements"]
    assert [r["id"] for r in kept] == [size["id"], variables["id"], added["id"]]
    monkeypatch.undo()
    brain.on(document, "POST", "/reprocess")
    brain.work()
    after = [(r["kind"], r["statement"]) for r in brain.on(document)["requirements"]]
    assert sorted(after) == sorted([*SUGGESTED, ("sample_size", "Written by hand")])


# Review


def test_deciding_and_verifying(brain):
    document = brain.processed()
    first, *others = document["requirements"]
    changed = brain.decide(document, first, "rejected")
    assert changed["requirements"][0] == first | {"decision": "rejected"}
    # Pressing the same choice again clears it.
    assert brain.decide(document, first, "pending") == document
    error = brain.on(document, "POST", "/verify", 409)
    assert error == {"code": "invalid", "message": "Decide on every requirement first."}

    for requirement in document["requirements"]:
        brain.decide(document, requirement, "rejected")
    error = brain.on(document, "POST", "/verify", 409)
    assert error["message"] == "Confirm at least one requirement first."

    brain.decide(document, others[0], "confirmed")
    verified = brain.on(document, "POST", "/verify")
    assert (verified["status"], verified["verified"]) == ("processed", True)
    assert brain.on(document) == verified
    assert brain.activity()[0] == ("methodology_verified", "plan.txt v1")


def test_a_verified_version_is_locked(brain):
    document = brain.verified()
    brain.add(document, status=409)
    brain.decide(document, document["requirements"][0], "rejected", 409)
    brain.on(document, "POST", "/verify", 409)
    error = brain.on(document, "POST", "/reprocess", 409)
    assert error["message"] == "A verified methodology version cannot be reprocessed."
    assert brain.on(document) == document
    assert brain.upload()["version"] == 2  # this is how it can be changed


def test_adding_requirements(brain):
    document = brain.processed(content=b"Plants are green.")
    details = brain.add(document, "groups_conditions", "  Control,\ntreated ")
    [requirement] = details["requirements"]
    assert requirement == {
        "id": requirement["id"], "kind": "groups_conditions",
        "statement": "Control,\ntreated", "source": None, "decision": "confirmed",
    }  # fmt: skip
    brain.add(document, "sample_size", "Enough plants")
    with brain.sessions() as session:
        rows = session.scalars(
            select(DocumentRequirement).order_by(DocumentRequirement.position)
        ).all()
    assert rows[0].interpretation["groups"] == ["Control", "treated"]
    # Kept as written, but known to be unclear.
    assert (rows[1].statement, rows[1].interpretation) == ("Enough plants", None)
    assert {row.decided_by for row in rows} == {"alice"}


@pytest.mark.parametrize(
    "body, message",
    [
        ({"kind": "sample_size", "statement": "  "}, "Describe the requirement."),
        ({"kind": "sample_size", "statement": "a" * 301}, None),
        ({"kind": "variable", "statement": "a"}, None),
        ({"kind": "sample_size"}, None),
    ],
)
def test_invalid_requirements_are_refused(brain, body, message):
    document = brain.processed()
    error = brain.on(document, "POST", "/requirements", 422, json=body)
    assert error["code"] == "invalid" and message in (None, error["message"])
    assert brain.on(document) == document


def test_requirements_of_other_documents_are_not_found(brain):
    one, two = brain.processed(), brain.processed()
    error = brain.decide(one, two["requirements"][0], "confirmed", 404)
    assert error["message"] == "This requirement does not exist."
    assert brain.on(two) == two


def test_a_decision_cannot_slip_in_during_verification(brain):
    """The other request waits until the document is verified, and is then refused."""
    document = brain.processed(content=b"Plants are green.")
    [requirement] = brain.add(document)["requirements"]
    errors = []
    rival = threading.Thread(
        target=lambda: errors.append(brain.decide(document, requirement, "pending", 409))
    )
    state = brain.env.app.state
    with brain.sessions() as session:
        service = DocumentService(session, state.storage, state.settings, state.jobs)
        ids = brain.env.project_id, uuid.UUID(document["id"])
        with service._reviewing(*ids) as view:  # as ``verify`` does
            rival.start()
            rival.join(0.5)
            assert rival.is_alive()
            view.document.status = DocumentStatus.PROCESSED
            view.document.verified_at = utc_now()
    rival.join()
    assert errors[0]["message"] == "This document is not open for review."
    assert brain.on(document)["requirements"][0]["decision"] == "confirmed"


# Originals


def test_the_original_is_downloaded_unchanged(brain):
    content = b"\xef\xbb\xbfTrial \xc3\xa9\r\nof 60 plants\r\n"
    document = brain.upload("Plan é 1.txt", content)
    response = brain.env.client.get(
        f"/api/v1{brain.project}/documents/{document['id']}/original"
    )
    assert response.content == content
    headers = response.headers
    assert headers["content-length"] == str(len(content))
    assert headers["content-type"] == "application/octet-stream"
    assert headers["x-content-type-options"] == "nosniff"
    assert headers["content-disposition"] == (
        "attachment; filename*=UTF-8''Plan%20%C3%A9%201.txt"
    )


def test_a_missing_original_is_reported(brain):
    document = brain.upload()
    with brain.sessions() as session:
        key = session.scalars(select(ProjectFile)).one().storage_key
    brain.env.app.state.storage.discard(key)
    error = brain.on(document, path="/original", status=404)
    assert error["message"] == "The original file could not be found."


# Deleting


def test_deleting_removes_everything(brain):
    keep = brain.processed("keep.txt")
    document = brain.verified()
    assert brain.on(document, "DELETE", status=204) is None
    assert brain.on(document, status=404) == {
        "code": "not_found", "message": "This document does not exist.",
    }  # fmt: skip
    assert [d["id"] for d in brain.list()] == [keep["id"]]
    assert brain.on(keep) == keep
    brain.work()  # the file is deleted by a job
    assert brain.count(ProjectFile) == brain.count(DocumentPassage) == 1
    assert brain.count(DocumentRequirement) == len(SUGGESTED)
    assert len(brain.env.stored_files()) == 1
    assert brain.activity()[0] == ("document_deleted", "plan.txt")


def test_a_document_that_other_records_use_is_kept(brain):
    document = brain.processed()
    with brain.sessions() as session:
        file_id = str(session.scalars(select(ProjectFile)).one().id)
    body = {"kind": "background", "title": "T", "file_id": file_id}
    url = f"/api/projects/{brain.env.project_id}/research"
    assert brain.env.client.post(url, json=body).status_code == 201
    error = brain.on(document, "DELETE", status=409)
    assert error["message"] == "Other records refer to this document."
    assert brain.on(document) == document
    assert len(brain.env.stored_files()) == 1


def test_deleting_before_processing_starts(brain):
    document = brain.upload()
    brain.on(document, "DELETE", status=204)
    brain.work()
    assert brain.list() == brain.env.stored_files() == []


@pytest.mark.parametrize("moment", ["open", "read"])
def test_deleting_while_it_is_being_processed(brain, monkeypatch, moment):
    document = brain.upload()

    def delete():
        brain.on(document, "DELETE", status=204)

    if moment == "open":
        original_open = LocalOriginalStorage.open

        def open_and_delete(self, key):
            stream = original_open(self, key)
            delete()  # Windows can't delete the file now
            return stream

        monkeypatch.setattr(LocalOriginalStorage, "open", open_and_delete)
    else:
        process = IngestionService.process

        def process_and_delete(self, record):
            process(self, record)
            delete()

        monkeypatch.setattr(IngestionService, "process", process_and_delete)
    brain.work()
    assert brain.list() == brain.env.stored_files() == []
    for model in (ProjectFile, DocumentPassage, DocumentRequirement):
        assert brain.count(model) == 0


# The project overview


def test_overview_uses_the_documents(brain):
    field, pots = brain.experiment("Field"), brain.experiment("Pots")

    def shown():
        overview = brain.overview()
        return overview["brain"]["status"], [
            e["methodology"] and (e["methodology"]["filename"], e["methodology"]["verified"])
            for e in overview["experiments"]
        ]

    assert shown() == ("empty", [None, None])
    brain.upload("general.txt")
    assert shown() == ("processing", [None, None])  # not readable yet
    brain.work()
    assert shown() == ("needs_review", [("general.txt", False)] * 2)
    own = brain.verified(name="own.txt", experimentId=field["id"])
    brain.processed("newer.txt")
    # One for the experiment itself goes before a newer one for the whole project.
    assert shown() == ("needs_review", [("own.txt", True), ("newer.txt", False)])
    brain.processed("paper.txt", category="research_context", experimentId=pots["id"])
    overview = brain.overview()
    assert overview["brain"] == {
        "status": "needs_review", "totalDocuments": 4, "methodologyDocuments": 3,
        "contextDocuments": 1,
    }  # fmt: skip
    assert overview["experiments"][0]["methodology"] == {
        "documentId": own["id"], "filename": "own.txt", "version": 1, "verified": True,
    }  # fmt: skip


def test_a_failed_document_needs_attention(brain):
    brain.verified()
    assert brain.overview()["brain"]["status"] == "ready"
    brain.processed("broken.pdf", b"%PDF-1.4 broken")
    assert brain.overview()["brain"]["status"] == "needs_review"


# Access


def test_other_users_and_projects_see_nothing(brain, other_project):
    document = brain.processed()
    requirement = document["requirements"][0]
    base = f"{brain.project}/documents"
    calls = [
        ("GET", "", {}),
        ("DELETE", "", {}),
        ("GET", "/original", {}),
        ("POST", "/reprocess", {}),
        ("POST", "/verify", {}),
        ("POST", "/requirements", {"json": {"kind": "sample_size", "statement": "2 pots"}}),
        ("PUT", f"/requirements/{requirement['id']}", {"json": {"decision": "confirmed"}}),
    ]
    elsewhere = f"/projects/{other_project}/documents/{document['id']}"
    for method, path, options in calls:
        mine = f"{base}/{document['id']}{path}"
        error = brain.call(method, mine, 404, headers=BOB, **options)
        assert error["message"] == "This project does not exist."
        error = brain.call(method, elsewhere + path, 404, **options)
        assert error["message"] == "This document does not exist."
        error = brain.call(method, f"{base}/nonsense{path}", 404, **options)
        assert error["message"] == "This document does not exist."
    brain.call("GET", base, 404, headers=BOB)
    files = {"file": ("plan.txt", PLAN)}
    data = {"category": "methodology"}
    brain.call("POST", base, 404, headers=BOB, files=files, data=data)
    assert brain.on(document) == document
    assert brain.count(Document) == len(brain.env.stored_files()) == 1


def test_the_list_needs_one_query_for_any_number(brain, monkeypatch):
    queries = []
    execute = Session.execute
    monkeypatch.setattr(
        Session, "execute", lambda *a, **k: queries.append(1) or execute(*a, **k)
    )

    def count():
        queries.clear()
        brain.list()
        return len(queries)

    brain.upload()
    one = count()
    for _ in range(3):
        brain.upload()
    assert count() == one
