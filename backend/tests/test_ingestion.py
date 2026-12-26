import io
import zipfile
from concurrent.futures import ThreadPoolExecutor

import pytest
from conftest import CSV
from defusedxml import EntitiesForbidden
from sqlalchemy.exc import OperationalError

from app.database.models import ProcessingStatus, SourceType
from app.database.repositories import FileRepository
from app.ingestion import service as service_module
from app.ingestion.errors import IngestionError, ParseError
from app.ingestion.incoming import IncomingFile
from app.ingestion.parsers import parse_csv, parse_txt, parse_xlsx
from app.ingestion.service import IngestionService
from app.ingestion.storage import LocalOriginalStorage
from app.ingestion.validation import validate


def ingest(env, incoming):
    with env.app.state.session_factory() as session:
        service = IngestionService(
            env.settings, env.app.state.storage, FileRepository(session)
        )
        return service.ingest(incoming, project_id=env.project_id, uploaded_by="alice")


def drive_file(file_id, name="data.csv"):
    return IncomingFile(
        filename=name,
        stream=io.BytesIO(CSV),
        source_type=SourceType.GOOGLE_DRIVE,
        content_type="text/csv",
        source_file_id=file_id,
    )


def test_cloud_files_use_the_same_pipeline(env):
    first = ingest(env, drive_file("drive-1"))
    same_name = ingest(env, drive_file("drive-2"))
    renamed = ingest(env, drive_file("drive-1", name="renamed.csv"))

    assert first.source_type is SourceType.GOOGLE_DRIVE
    assert first.source_file_id == "drive-1"
    assert first.processing_status is ProcessingStatus.COMPLETED
    # Versions follow the provider's file ID, not the name.
    assert (first.version, same_name.version, renamed.version) == (1, 1, 2)


def test_original_is_removed_if_it_cannot_be_recorded(env, monkeypatch):
    def fail(*_args, **_kwargs):
        raise OperationalError("insert", {}, Exception("down"))

    monkeypatch.setattr(FileRepository, "add_as_next_version", fail)
    with pytest.raises(IngestionError) as error:
        ingest(env, drive_file("drive-1"))
    assert error.value.code == "record_error"
    assert env.stored_files() == []


def test_type_without_parser_stays_pending(env, monkeypatch):
    monkeypatch.setattr(service_module, "PARSERS", {})
    record = ingest(env, drive_file("drive-1"))
    assert record.processing_status is ProcessingStatus.PENDING


def test_unexpected_parser_crash_marks_failed_without_details(env, monkeypatch):
    def crash(_stream):
        raise RuntimeError("cell value 12.5")

    monkeypatch.setattr(service_module, "PARSERS", {"csv": crash})
    record = ingest(env, drive_file("drive-1"))
    assert record.processing_status is ProcessingStatus.FAILED
    assert "12.5" not in record.processing_error


@pytest.mark.parametrize("_round", range(20))
def test_simultaneous_uploads_get_distinct_versions(env, _round):
    with ThreadPoolExecutor(4) as pool:
        records = list(pool.map(lambda _: ingest(env, drive_file("same")), range(4)))
    assert sorted(r.version for r in records) == [1, 2, 3, 4]


def test_storage_is_write_once_and_contained(tmp_path):
    storage = LocalOriginalStorage(tmp_path / "originals")
    storage.save("p/a.csv", io.BytesIO(b"first"))
    with pytest.raises(FileExistsError):
        storage.save("p/a.csv", io.BytesIO(b"second"))
    with storage.open("p/a.csv") as original:
        assert original.read() == b"first"
    with pytest.raises(PermissionError):
        (tmp_path / "originals/p/a.csv").open("wb")
    with pytest.raises(ValueError):
        storage.save("../outside.csv", io.BytesIO(b"x"))
    storage.discard("p/a.csv")


def test_interrupted_write_leaves_nothing(tmp_path):
    class Broken(io.BytesIO):
        def read(self, *_args):
            raise OSError("connection lost")

    storage = LocalOriginalStorage(tmp_path)
    with pytest.raises(OSError):
        storage.save("p/a.csv", Broken())
    assert not (tmp_path / "p/a.csv").exists()


def test_workbook_that_expands_too_far_is_rejected(make_env):
    env = make_env(max_xlsx_uncompressed_bytes=10_000)
    bomb = io.BytesIO()
    with zipfile.ZipFile(bomb, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("[Content_Types].xml", "x")
        archive.writestr("xl/workbook.xml", "0" * 1_000_000)
    incoming = IncomingFile("a.xlsx", bomb, SourceType.LOCAL_UPLOAD)
    with pytest.raises(IngestionError) as error:
        validate(incoming, env.settings)
    assert error.value.code == "file_too_large"


@pytest.mark.parametrize("name", ["", "a\x00.csv", "a\n.csv", "a" * 252 + ".csv"])
def test_unusable_filenames_are_rejected(env, name):
    incoming = IncomingFile(name, io.BytesIO(CSV), SourceType.LOCAL_UPLOAD)
    with pytest.raises(IngestionError) as error:
        validate(incoming, env.settings)
    assert error.value.code == "invalid_filename"


def test_unicode_filenames_are_accepted(env):
    name = "Pflanzenhöhe\u00a0測定.csv"
    incoming = IncomingFile(name, io.BytesIO(CSV), SourceType.LOCAL_UPLOAD)
    assert validate(incoming, env.settings).name == "csv"


@pytest.mark.parametrize(
    "content, encoding, delimiter, rows",
    [
        (b"\xef\xbb\xbfa,b\n1,2\n", "utf-8-sig", ",", 2),
        ("a;b\n1,5;2\n".encode("utf-16"), "utf-16", ";", 2),
        ("temp °C\n21\n".encode("cp1252"), "cp1252", ",", 2),
        (b'a,b\n"line\nbreak",2\n1,2,3\n', "utf-8-sig", ",", 3),
    ],
)
def test_csv_summary(content, encoding, delimiter, rows):
    assert parse_csv(io.BytesIO(content)) == {
        "encoding": encoding,
        "delimiter": delimiter,
        "row_count_including_header": rows,
    }


def test_malformed_csv_raises():
    with pytest.raises(ParseError):
        parse_csv(io.BytesIO(b'a,b\n"open,2\n'))


def test_xlsx_and_txt_summaries(xlsx_bytes):
    assert parse_xlsx(io.BytesIO(xlsx_bytes)) == {
        "sheets": [{"name": "Heights", "row_count_including_header": 3}]
    }
    assert parse_txt(io.BytesIO("21 °C".encode()))["character_count"] == 5


def test_xlsx_entity_expansion_is_blocked(xlsx_bytes):
    """A "billion laughs" sheet must fail instead of expanding."""
    attacked = io.BytesIO()
    with (
        zipfile.ZipFile(io.BytesIO(xlsx_bytes)) as source,
        zipfile.ZipFile(attacked, "w") as target,
    ):
        for name in source.namelist():
            data = source.read(name)
            if name.startswith("xl/worksheets/"):
                body = data[data.index(b"<worksheet") :]
                data = b'<!DOCTYPE x [<!ENTITY e "boom">]>' + body
            target.writestr(name, data)
    with pytest.raises(Exception) as error:
        parse_xlsx(attacked)
    cause = error.value.__cause__ or error.value.__context__ or error.value
    assert isinstance(cause, EntitiesForbidden)
