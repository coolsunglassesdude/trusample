"""New files are read in a process of their own. Most of these tests start real ones."""

import io
import json
import logging
import subprocess
import sys
import time
import zlib
from types import SimpleNamespace

import pytest
from conftest import CSV, read_here
from fastapi.testclient import TestClient
from sqlalchemy import select
from test_documents import make_docx, make_pdf
from test_v1_datasets import Data
from test_v1_documents import Brain

from app.config import Settings
from app.database.models import Job, JobStatus, ProjectMember
from app.ingestion import isolation, reader
from app.ingestion.errors import ParseError
from app.ingestion.isolation import FileReadError, read_apart
from app.jobs.queue import JobKind
from app.project_brain.errors import InvalidError

real_process = pytest.mark.real_process
TOO_SLOW = (
    "This file could not be processed, because reading it took longer than {} seconds."
    " Try a smaller or simpler version of it."
)


def slow_pdf():
    """A small file that takes many minutes: 1,000 pages share the same slow content."""
    count = 1000
    content = zlib.compress(b"q 1 0 0 1 0 0 cm Q " * 100_000 + b"BT /F1 9 Tf (a) Tj ET")
    kids = b" ".join(b"%d 0 R" % (5 + n) for n in range(count))
    objects = [
        b"<</Type/Catalog/Pages 2 0 R>>",
        b"<</Type/Pages/Kids[%s]/Count %d>>" % (kids, count),
        b"<</Length %d/Filter/FlateDecode>>stream\n%s\nendstream"
        % (len(content), content),
        b"<</Type/Font/Subtype/Type1/BaseFont/Helvetica>>",
    ]
    objects += [
        b"<</Type/Page/Parent 2 0 R/MediaBox[0 0 9 9]/Contents 3 0 R"
        b"/Resources<</Font<</F1 4 0 R>>>>>>"
    ] * count
    data, offsets = b"%PDF-1.4\n", []
    for number, item in enumerate(objects, 1):
        offsets.append(len(data))
        data += b"%d 0 obj%sendobj\n" % (number, item)
    start = len(data)
    data += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objects) + 1)
    data += b"".join(b"%010d 00000 n \n" % offset for offset in offsets)
    return data + b"trailer<</Size %d/Root 1 0 R>>\nstartxref\n%d\n%%%%EOF" % (
        len(objects) + 1,
        start,
    )


def settings(**options):
    return Settings(_env_file=None, **options)


@pytest.fixture
def opened(tmp_path):
    """Write a file and open it, as the storage does."""
    streams = []

    def write(content):
        path = tmp_path / f"{len(streams)}.bin"
        path.write_bytes(content)
        streams.append(path.open("rb"))
        return streams[-1]

    yield write
    for stream in streams:
        stream.close()


@pytest.fixture
def script(monkeypatch):
    """Run something else in the process."""

    def use(code):
        monkeypatch.setattr(isolation, "_START", code)

    return use


# What the process does


@real_process
@pytest.mark.parametrize("file_type", ["txt", "pdf", "docx", "csv", "xlsx"])
def test_every_type_gives_the_same_as_without_a_process(
    opened, xlsx_bytes, tmp_path, file_type
):
    content = {
        "txt": "Methods\nPlants were 5 µm – tall.\n".encode(),
        "pdf": make_pdf([(72, 700, 12, "Plants were grown.")]),
        "docx": make_docx("<w:p><w:r><w:t>Plants were grown.</w:t></w:r></w:p>"),
        "csv": CSV,
        "xlsx": xlsx_bytes,
    }[file_type]
    if hasattr(content, "read"):
        content = content.read()
    tasks = {"content": {}}
    if file_type in ("csv", "xlsx"):
        tasks["table"] = {"sheet_name": None, "header_row": None}
    limits = {name: getattr(settings(), name) for name in isolation._LIMITS}
    for task, options in tasks.items():
        options = {"file_type": file_type, **options}
        here = io.BytesIO() if task == "table" else None
        there = (tmp_path / "rows").open("x+b") if task == "table" else None
        expected = read_here(
            io.BytesIO(content),
            {"task": task, "options": options, "limits": limits},
            here,
        )
        found = read_apart(task, opened(content), settings(), rows=there, **options)
        assert found == expected["result"]
        if there:
            with there:
                assert there.read() == b""  # it is at the end
                there.seek(0)
                assert there.read() == here.getvalue() != b""


@real_process
def test_known_problems_keep_their_message(opened, tmp_path):
    with pytest.raises(ParseError) as unreadable:
        read_apart("content", opened(b" \n"), settings(), file_type="txt")
    assert unreadable.value.code == "empty_document"
    options = {"file_type": "csv", "sheet_name": None, "header_row": None}
    limited = settings(max_dataset_cells=1)
    with (tmp_path / "rows").open("x+b") as rows:
        with pytest.raises(InvalidError) as refused:
            read_apart("table", opened(CSV), limited, rows=rows, **options)
    assert refused.value.code == "dataset_too_large"


@real_process
def test_it_sees_no_settings_and_no_path(opened, script, monkeypatch):
    for name in ("DATABASE_URL", "ANTHROPIC_API_KEY", "SMTP_PASSWORD"):
        monkeypatch.setenv(f"TRUSAMPLE_{name}", "secret")
    monkeypatch.setenv("ANTHROPIC_API_KEY", "secret")
    script(
        "import json, os, sys;"
        " print(json.dumps({'result': [dict(os.environ), sys.argv]}))"
    )
    private = settings(anthropic_api_key="secret", database_url="postgresql://secret/x")
    stream = opened(CSV)
    environment, arguments = read_apart("content", stream, private, file_type="csv")
    assert "secret" not in json.dumps([environment, arguments])
    assert stream.name not in json.dumps([environment, arguments])
    names = {name.upper() for name in environment}
    # Python itself may add the last two.
    assert names <= {
        *isolation._ENVIRONMENT,
        isolation.REQUEST_VARIABLE,
        "LC_CTYPE",
        "PYTHONUSERBASE",
    }


@real_process
def test_it_leaves_nothing_in_the_current_folder(opened, tmp_path, monkeypatch):
    """Windows makes a folder "%SystemDrive%" there if that variable is missing."""
    folder = tmp_path / "current"
    folder.mkdir()
    monkeypatch.chdir(folder)
    read_apart("content", opened(CSV), settings(), file_type="csv")
    assert list(folder.iterdir()) == []


@real_process
@pytest.mark.parametrize(
    "code",
    ["import os; os._exit(3)", "print('secret')", "raise SystemExit('secret')"],
)
def test_a_process_that_breaks_off_is_only_an_unreadable_file(
    opened, script, caplog, code
):
    script(code)
    with pytest.raises(FileReadError) as error:
        read_apart("content", opened(CSV), settings(), file_type="csv")
    assert "secret" not in caplog.text + str(error.value)


def test_unexpected_errors_reveal_only_their_type(monkeypatch, caplog):
    monkeypatch.setattr(
        isolation, "_run", lambda *_: {"error": "unexpected", "type": "KeyError"}
    )
    with pytest.raises(FileReadError):
        read_apart("content", io.BytesIO(), settings(), file_type="csv")
    assert "File reading failed error=KeyError" in caplog.text


def test_too_much_memory_is_explained(monkeypatch):
    def fail(*_, **__):
        raise MemoryError

    monkeypatch.setitem(reader.TASKS, "content", fail)
    with pytest.raises(ParseError, match="needs too much memory") as error:
        read_apart("content", io.BytesIO(), settings(), file_type="csv")
    assert error.value.code == "processing_memory"


@real_process
@pytest.mark.skipif(sys.platform == "win32", reason="Windows has no such limit")
def test_memory_is_limited(opened, script):
    script(
        "import sys; sys.path.insert(0, sys.argv[1]);"
        " from app.ingestion import reader;"
        " reader.TASKS['content'] = lambda *_, **__: bytearray(2**30);"
        " reader.main()"
    )
    limited = settings(max_file_processing_memory_bytes=512 * 2**20)
    with pytest.raises(ParseError, match="needs too much memory"):
        read_apart("content", opened(CSV), limited, file_type="csv")


# The time limit


@real_process
def test_a_slow_file_is_stopped(opened, tmp_path, caplog):
    stream = opened(slow_pdf())
    started = time.monotonic()
    with pytest.raises(ParseError) as error:
        read_apart(
            "content",
            stream,
            settings(max_file_processing_seconds=3),
            file_type="pdf",
        )
    assert 3 <= time.monotonic() - started < 6
    assert error.value.code == "processing_timeout"
    assert str(error.value) == TOO_SLOW.format(3)
    assert "File reading stopped: too slow" in caplog.text
    # Windows refuses this as long as any process still has the file open.
    stream.close()
    (tmp_path / "0.bin").unlink()


@real_process
def test_it_stops_itself_if_the_server_is_gone(opened, monkeypatch):
    commands = []

    def run(command, **options):
        commands.append((command, options))
        return SimpleNamespace(returncode=0, stdout=b'{"result": {}}')

    with monkeypatch.context() as patch:
        patch.setattr(subprocess, "run", run)
        limit = settings(max_file_processing_seconds=1)
        read_apart("content", opened(slow_pdf()), limit, file_type="pdf")
    [(command, options)] = commands
    del options["timeout"]  # as if nobody were left to stop it
    started = time.monotonic()
    assert subprocess.run(command, **options, timeout=30).returncode == 1
    assert time.monotonic() - started > 5


def test_the_time_is_for_both_readings_of_a_dataset(make_env, monkeypatch):
    data = Data(make_env(max_file_processing_seconds=100))
    given = []

    def read(task, *args, seconds=None, **options):
        given.append(seconds)
        return read_apart(task, *args, seconds=seconds, **options)

    monkeypatch.setattr("app.ingestion.service.read_apart", read)
    monkeypatch.setattr("app.dataset.service.read_apart", read)
    clock = iter([1000, 1070])
    monkeypatch.setattr(
        "app.dataset.versions.time", SimpleNamespace(monotonic=lambda: next(clock))
    )
    assert data.read()["dataset"]["status"] == "processed"
    assert given == [None, 30]  # None is all of it


@pytest.mark.parametrize("task", ["content", "table"])
def test_a_dataset_that_is_too_slow_says_so(data, monkeypatch, task):
    def run(stream, request, rows):
        if request["task"] == task:
            raise subprocess.TimeoutExpired("python", 120)
        return read_here(stream, request, rows)

    monkeypatch.setattr(isolation, "_run", run)
    overview = data.read()
    assert overview["dataset"]["status"] == "failed"
    assert overview["inspectionError"] == TOO_SLOW.format(120)
    with data.sessions() as session:  # it is not tried again
        assert session.scalars(select(Job.attempts)).all() == [1]
    assert not data.worker.run_next()


@pytest.fixture
def data(env):
    return Data(env)


# All together


@real_process
def test_a_slow_file_delays_nobody_else(make_env, caplog):
    """With one worker for files, which is the worst case."""
    caplog.set_level(logging.INFO, logger="app")
    env = make_env(max_file_processing_seconds=6, file_workers=1)
    brain = Brain(env)
    emailed = []
    env.app.state.jobs.register(
        "test_email",
        JobKind(lambda *_: emailed.append(time.monotonic()), lambda *_: None, "email"),
    )
    with env.app.state.session_factory() as session:
        session.add(ProjectMember(project_id=env.project_id, user_id="mallory"))
        session.commit()
    env.client.headers["X-User-Id"] = "mallory"
    slow = [
        brain.upload(f"slow{n}.pdf", slow_pdf(), category="research_context")
        for n in (1, 2)
    ]
    env.client.headers["X-User-Id"] = "alice"
    genuine = brain.upload("plan.txt")

    def status(document):
        return brain.on(document)["status"]

    def wait_until(condition, seconds):
        end = time.monotonic() + seconds
        while not condition():
            assert time.monotonic() < end, "It took too long"
            time.sleep(0.05)

    with TestClient(env.app):
        started = time.monotonic()
        with env.app.state.session_factory() as session:
            env.app.state.jobs.add(session, "test_email", {})
            session.commit()
        wait_until(lambda: emailed, 3)
        assert status(slow[0]) == "processing"  # it was not waited for

        # Alice was last in line, but it is her turn after one slow file.
        wait_until(lambda: status(genuine) != "processing", 15)
        assert status(genuine) == "needs_review"
        assert status(slow[1]) == "processing"
        assert time.monotonic() - started < 12

        wait_until(lambda: status(slow[1]) == "failed", 15)
    for document in slow:
        assert brain.on(document)["failureReason"] == TOO_SLOW.format(6)
    with env.app.state.session_factory() as session:
        jobs = session.scalars(select(Job)).all()
    assert {(job.status, job.attempts) for job in jobs} == {(JobStatus.COMPLETED, 1)}
