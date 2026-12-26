import hashlib
import logging
import uuid

import pytest
from conftest import CSV, XLSX_MIME

from app.database.models import ProcessingStatus, SourceType


def only_rejection(response, status=422):
    assert response.status_code == status, response.text
    assert response.json()["accepted"] == []
    [rejected] = response.json()["rejected"]
    return rejected["error"]["code"]


def test_single_upload_creates_standard_record(env):
    response = env.upload(("plants.csv", CSV, "text/csv"))

    assert response.status_code == 201
    [body] = response.json()["accepted"]
    [record] = env.records()
    assert body["id"] == str(record.id)
    assert record.project_id == env.project_id
    assert record.original_filename == "plants.csv"
    assert record.source_type is SourceType.LOCAL_UPLOAD
    assert record.file_type == "csv"
    assert record.version == 1
    assert record.uploaded_by == "alice"
    assert record.uploaded_at is not None
    assert record.size_bytes == len(CSV)
    assert record.sha256 == hashlib.sha256(CSV).hexdigest()
    assert record.processing_status is ProcessingStatus.COMPLETED
    assert record.processing_error is None
    assert record.parse_summary["row_count_including_header"] == 3
    assert body["uploaded_at"].endswith("Z")


def test_multiple_types_upload_and_bytes_are_preserved(env, xlsx_bytes):
    originals = {
        "plants.csv": (CSV, "text/csv"),
        "heights.xlsx": (xlsx_bytes, XLSX_MIME),
        "notes.txt": ("Day 1: 21 °C\n".encode("cp1252"), "text/plain"),
    }
    response = env.upload(*[(n, data, mime) for n, (data, mime) in originals.items()])

    assert response.status_code == 201
    assert response.json()["rejected"] == []
    records = env.records()
    assert len(records) == 3
    for record in records:
        assert record.processing_status is ProcessingStatus.COMPLETED
        stored = (env.settings.storage_dir / record.storage_key).read_bytes()
        assert stored == originals[record.original_filename][0]


def test_mixed_batch_keeps_valid_files(env):
    response = env.upload(("a.csv", CSV, "text/csv"), ("b.exe", b"MZ", "text/plain"))

    assert response.status_code == 207
    assert [f["original_filename"] for f in response.json()["accepted"]] == ["a.csv"]
    [rejected] = response.json()["rejected"]
    assert (rejected["index"], rejected["filename"]) == (1, "b.exe")
    assert len(env.stored_files()) == 1


@pytest.mark.parametrize(
    "name, content, mime, code",
    [
        ("scan.pdf", b"%PDF-1.7", "application/pdf", "unsupported_file_type"),
        ("old.xls", b"\xd0\xcf\x11\xe0", "application/vnd.ms-excel", "unsupported_file_type"),
        ("data.csv.exe", b"MZ", "text/csv", "unsupported_file_type"),
        ("data", CSV, "text/csv", "unsupported_file_type"),
        ("data.csv", CSV, "image/png", "invalid_mime_type"),
        ("data.csv", b"%PDF-1.7 text", "text/csv", "invalid_signature"),
        ("data.csv", b"a,b\x00\x01\x02", "text/csv", "invalid_signature"),
        ("data.xlsx", CSV, XLSX_MIME, "invalid_signature"),
        ("data.csv", b"", "text/csv", "empty_file"),
    ],
)
def test_invalid_files_are_rejected_and_nothing_is_kept(env, name, content, mime, code):
    assert only_rejection(env.upload((name, content, mime))) == code
    assert env.records() == []
    assert env.stored_files() == []


def test_allowed_types_are_configurable(make_env):
    env = make_env(allowed_file_types=["txt"])
    response = env.upload(("a.csv", CSV, "text/csv"))
    assert only_rejection(response) == "unsupported_file_type"


def test_oversized_file_is_rejected(make_env):
    env = make_env(max_file_size_bytes=len(CSV))
    assert env.upload(("ok.csv", CSV, "text/csv")).status_code == 201
    response = env.upload(("big.csv", CSV + b"x", "text/csv"))
    assert only_rejection(response) == "file_too_large"


@pytest.mark.parametrize("chunked", [False, True])
def test_oversized_request_is_stopped(make_env, chunked):
    env = make_env(max_request_size_bytes=1000)
    body = (
        b'--X\r\nContent-Disposition: form-data; name="files"; filename="a.txt"\r\n'
        b"Content-Type: text/plain\r\n\r\n" + b"a" * 5000 + b"\r\n--X--\r\n"
    )
    pieces = (body[i : i + 500] for i in range(0, len(body), 500))
    response = env.client.post(
        f"/api/projects/{env.project_id}/files",
        content=pieces if chunked else body,
        headers={"Content-Type": "multipart/form-data; boundary=X"},
    )
    assert response.status_code == 413
    assert response.json()["detail"]["code"] == "request_too_large"
    assert env.records() == []


def test_too_many_files(make_env):
    env = make_env(max_files_per_request=1)
    response = env.upload(("a.csv", CSV, "text/csv"), ("b.csv", CSV, "text/csv"))
    assert response.status_code == 413
    assert env.records() == []


def test_corrupted_workbook_is_rejected(env, xlsx_bytes):
    truncated = xlsx_bytes[: len(xlsx_bytes) // 2]
    assert only_rejection(env.upload(("a.xlsx", truncated, XLSX_MIME))) == "corrupted_file"
    assert env.stored_files() == []


def test_unparseable_file_is_kept_and_marked_failed(env):
    content = b'id,note\n1,"never closed\n'
    response = env.upload(("bad.csv", content, "text/csv"))

    assert response.status_code == 201
    [body] = response.json()["accepted"]
    assert body["processing_status"] == "failed"
    assert "malformed" in body["processing_error"]
    [record] = env.records()
    assert record.processing_status is ProcessingStatus.FAILED
    assert record.parse_summary is None
    [stored] = env.stored_files()
    assert stored.read_bytes() == content


def test_project_must_exist(env):
    response = env.upload(("a.csv", CSV, "text/csv"), project=uuid.uuid4())
    assert response.status_code == 404
    assert response.json()["detail"]["code"] == "project_not_found"
    malformed = env.upload(("a.csv", CSV, "text/csv"), project="not-an-id")
    assert malformed.status_code == 422
    assert env.stored_files() == []


def test_access_is_enforced(env):
    file = ("a.csv", CSV, "text/csv")
    assert env.upload(file, headers={"X-User-Id": "mallory"}).status_code == 403
    assert env.upload(file, headers={"X-User-Id": ""}).status_code == 401
    assert env.stored_files() == []


def test_everything_is_refused_until_auth_is_configured(make_env):
    env = make_env(auth_mode="disabled")
    response = env.upload(("a.csv", CSV, "text/csv"))
    assert response.status_code == 503
    assert response.json()["detail"]["code"] == "auth_not_configured"


def test_storage_failure(env, monkeypatch):
    def fail(*_args):
        raise OSError("disk full at /secret/path")

    monkeypatch.setattr(env.app.state.storage, "save", fail)
    response = env.upload(("a.csv", CSV, "text/csv"))
    assert only_rejection(response, status=500) == "storage_error"
    assert "secret" not in response.text
    assert env.records() == []


def test_same_name_creates_new_version_without_overwriting(env):
    revised = CSV + b"P3,9\r\n"
    env.upload(("plants.csv", CSV, "text/csv"))
    response = env.upload(("plants.csv", revised, "text/csv"))

    assert response.json()["accepted"][0]["version"] == 2
    contents = {
        r.version: (env.settings.storage_dir / r.storage_key).read_bytes()
        for r in env.records()
    }
    assert contents == {1: CSV, 2: revised}


def test_folder_upload_keeps_same_named_files_distinct(env):
    response = env.upload(
        ("study/a/data.csv", CSV, "text/csv"),
        ("study/b/data.csv", CSV, "text/csv"),
        source_type="local_folder",
    )
    accepted = response.json()["accepted"]
    assert [f["source_path"] for f in accepted] == ["study/a/data.csv", "study/b/data.csv"]
    assert [f["version"] for f in accepted] == [1, 1]
    assert {f["original_filename"] for f in accepted} == {"data.csv"}


def test_browser_cannot_claim_a_cloud_source(env):
    response = env.upload(("a.csv", CSV, "text/csv"), source_type="google_drive")
    assert response.status_code == 422
    assert env.records() == []


@pytest.mark.parametrize("source_type", ["local_upload", "local_folder"])
@pytest.mark.parametrize("name", ["../../evil.csv", "..\\..\\evil.csv", "/etc/evil.csv", "C:\\evil.csv"])
def test_path_traversal_names_are_harmless(env, name, source_type):
    response = env.upload((name, CSV, "text/csv"), source_type=source_type)

    assert response.status_code == 201
    [record] = env.records()
    assert record.original_filename == "evil.csv"
    assert record.source_path is None
    [stored] = env.stored_files()
    assert stored.name == f"{record.id}.csv"
    assert stored.parent.name == str(env.project_id)


def test_responses_and_logs_do_not_leak(env, caplog):
    caplog.set_level(logging.DEBUG, logger="app")
    good = env.upload(("secret_trial.csv", CSV, "text/csv"))
    env.upload(("secret_trial.csv", b'"confidential', "text/csv"))

    assert "storage" not in good.text
    assert str(env.settings.storage_dir) not in good.text
    assert "Ingested" in caplog.text
    assert "secret_trial" not in caplog.text
    assert "confidential" not in caplog.text
