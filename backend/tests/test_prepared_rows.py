"""The prepared copy of a dataset's rows: what is in it, and that none is left behind."""

import datetime as dt
import io
import shutil
import threading
import uuid
import zlib
from itertools import islice

import pytest
from conftest import CSV, read_here
from sqlalchemy import func, select
from test_datasets import make_xlsx
from test_v1_datasets import YIELD, at_once
from test_v1_documents import BOB
from test_v1_project_deletion import Deleting

from app import cleanup
from app.checks.service import MAX_AFFECTED_ROWS
from app.checks.table import read_table
from app.config import MB, Settings
from app.database.models import (
    Dataset,
    DatasetVersion,
    Job,
    JobStatus,
    ProjectMember,
    utc_now,
)
from app.dataset import rows as rows_module
from app.dataset import service as service_module
from app.dataset import versions as versions_module
from app.dataset.display import as_text
from app.dataset.profile import data_rows
from app.dataset.reading import (
    FORMULA_WITHOUT_RESULT,
    NO_TABLE,
    Table,
    is_blank,
    open_table,
)
from app.dataset.rows import DamagedRowsError, PreparedRows, RowsWriter
from app.ingestion import isolation
from app.ingestion.storage import LocalOriginalStorage
from app.project_brain import deletion
from app.project_brain.errors import InvalidError
from app.usage import UsageLimits

PREPARING = "This dataset is being prepared for viewing. Try again in a moment."
DAMAGED = "The file could not be read. It may be damaged."


class Prepared(Deleting):
    def copies(self):
        """Every file that has to do with prepared rows, also unfinished ones."""
        root = self.env.settings.storage_dir
        return [p for p in root.glob("*/rows/*/*") if p.is_file()]

    def tables(self):
        with self.sessions() as session:
            return session.scalars(select(Dataset)).all()

    def assert_consistent(self, count):
        """Exactly the files that the records know, and their sizes are counted."""
        tables = [t for t in self.tables() if t.rows_key]
        root = self.env.settings.storage_dir
        assert len(tables) == count
        assert {root / t.rows_key for t in tables} == set(self.copies())
        for table in tables:
            assert (root / table.rows_key).stat().st_size == table.rows_bytes

    def stored_bytes(self, user="alice"):
        with self.sessions() as session:
            return UsageLimits(session, self.env.settings)._stored_bytes(user)

    def on_disk(self):
        return sum(path.stat().st_size for path in self.env.stored_files())

    def expire_leases(self):
        """As if the server had been gone for a while."""
        with self.sessions() as session:
            for job in session.scalars(select(Job).filter_by(status=JobStatus.RUNNING)):
                job.lease_expires_at = utc_now().replace(year=2000)
            session.commit()


@pytest.fixture
def lab(env, monkeypatch):
    monkeypatch.setattr(deletion, "_FILE_WAITS", (0, 0))
    return Prepared(env)


class Stopped(BaseException):
    """As if the server had stopped."""


# What is in it


def write(rows, max_bytes=200 * MB):
    stream = io.BytesIO()
    writer = RowsWriter(stream, max_bytes=max_bytes)
    for _ in writer.watch(iter(rows)):
        pass
    writer.finish()
    return stream


def numbered(rows):
    return [(number, list(row)) for number, row in enumerate(rows, start=2)]


VALUES = [
    "text", "", " ", "NA", "None", "007", "5 µm – 🌱", "a\nb", "\x00\ud800", "[1]",
    0, -1, 10**30, 1.5, 0.1 + 0.2, 1e-300, float("inf"), True, False, None,
    dt.datetime(2026, 5, 1), dt.datetime(2026, 5, 1, 8, 30, 0, 123456), dt.date(2026, 5, 1),
    dt.time(8, 30), dt.timedelta(days=2, seconds=5, microseconds=7),
    FORMULA_WITHOUT_RESULT, "x" * 500, "y" * 501, " " * 501, " " * 600 + "z",
    "end",
]  # fmt: skip


def same(one, other):
    return type(one) is type(other) and (one is other or one == other)


def test_every_value_keeps_its_type():
    [(number, row)] = PreparedRows(write([(7, VALUES)])).all()
    assert number == 7
    assert len(row) == len(VALUES)
    for expected, value in zip(VALUES, row):
        assert same(expected, value), (expected, value)


def test_values_are_shown_as_before_but_long_ones_are_cut():
    [(_, shown)] = PreparedRows(write([(7, VALUES)])).shown(0, 1, len(VALUES) + 2)
    expected = [as_text(value) for value in VALUES] + [None, None]
    expected = [f"{t[:500]}…" if t and len(t) > 500 else t for t in expected]
    assert shown == expected
    assert max(len(text) for text in shown if text) == 501


def test_an_unknown_type_is_not_guessed():
    with pytest.raises(TypeError):
        write([(2, [object()])])


@pytest.mark.parametrize("count", [0, 1, 199, 200, 201, 1000])
def test_pages_are_the_same_as_slices(count):
    rows = PreparedRows(write(numbered([n, f"P{n}"] for n in range(count))))
    everything = [(n + 2, [str(n), f"P{n}"]) for n in range(count)]
    assert rows.row_count == count
    for start in (0, 1, 150, 199, 200, 380, 999, 5000):
        for size in (1, 20, 100, 450):
            assert rows.shown(start, size, 2) == everything[start : start + size]
    wanted = {0, 1, 2, 201, 202, 203, 777, 10**9}
    assert rows.shown_numbers(wanted, 2) == [r for r in everything if r[0] in wanted]


def test_blank_rows_are_left_out_and_numbers_kept():
    rows = [(2, ["a"]), (3, [None, " "]), (4, []), (5, [None, "b", None, ""])]
    assert list(PreparedRows(write(rows)).all()) == [(2, ["a"]), (5, [None, "b"])]


def test_a_page_reads_only_its_own_block(monkeypatch):
    rows = PreparedRows(write(numbered([n] for n in range(10_000))))
    loaded = []
    load = PreparedRows._load_block
    monkeypatch.setattr(
        PreparedRows,
        "_load_block",
        lambda self, *args: loaded.append(args) or load(self, *args),
    )
    rows.shown(9_900, 100, 1)
    assert len(loaded) == 1


def test_showing_never_loads_long_texts(monkeypatch):
    rows = PreparedRows(write(numbered([["x" * 100_000 + str(n)] for n in range(50)])))
    monkeypatch.setattr(rows_module, "_BLOCK_BYTES", None)  # nothing is written any more
    sizes = []
    load = rows_module._load
    monkeypatch.setattr(
        rows_module, "_load", lambda data, size: sizes.append(size) or load(data, size)
    )
    assert len(rows.shown(0, 50, 1)) == 50
    assert sum(sizes) < 50 * 600


def test_the_widest_row_still_fits_in_a_block():
    row = [f"{n:04}" + "🌱" * 600 for n in range(1000)]
    rows = PreparedRows(write([(2, row), (3, row), (4, ["last"])]))
    assert [r for r in rows.all()] == [(2, row), (3, row), (4, ["last"])]


def test_a_text_that_is_repeated_a_million_times_is_refused():
    """Such an Excel file has only a few megabytes, and would fill gigabytes."""
    text = "x" * 32_000
    rows = ((n, [text] * 1000) for n in range(2, 1002))
    with pytest.raises(InvalidError) as error:
        write(rows, max_bytes=20 * MB)
    assert error.value.message.startswith("The table holds too much text.")
    assert next(rows)[0] < 50  # it stopped early


def test_what_was_written_within_the_limit_can_always_be_read():
    """The server checks the size again, and must not refuse it by a few bytes."""
    rows = numbered([["x" * (n % 700), n] for n in range(1000)])
    limit = PreparedRows(write(rows)).size_in_memory
    while True:
        try:
            assert PreparedRows(write(rows, limit)).size_in_memory <= limit
            break
        except InvalidError:
            limit += 1
    assert limit < PreparedRows(write(rows)).size_in_memory + 100


# Files that are not what they should be


def test_a_shortened_copy_is_noticed():
    data = write(numbered([n, "a"] for n in range(500))).getvalue()
    for length in {0, 1, 15, 16, *range(17, len(data), 97), len(data) - 1}:
        with pytest.raises(DamagedRowsError):
            PreparedRows(io.BytesIO(data[:length]))


def test_a_changed_copy_is_noticed():
    rows = numbered([n, "a" * n] for n in range(300))
    data = write(rows).getvalue()
    for position in range(0, len(data), 31):
        changed = bytearray(data)
        changed[position] ^= 0x55
        try:
            found = list(PreparedRows(io.BytesIO(changed)).all())
        except DamagedRowsError:
            continue
        assert found == [(n, row) for n, row in rows], position  # a harmless header bit


def craft(index, blocks=b""):
    packed = zlib.compress(index)
    return io.BytesIO(blocks + packed + len(packed).to_bytes(8, "big") + b"TRUROWS1")


BOMB = zlib.compress(b"[" + b" " * (40 * MB) + b"]")
# These would be read without any error, if they were not refused for their size.
BIG_ROW = zlib.compress(b"[[2,[" + b" " * (40 * MB) + b"1]]]")
ROW = zlib.compress(b"[[2,[1]]]")


@pytest.mark.parametrize(
    "stream",
    [
        craft(b"[" + b" " * (40 * MB) + b"]"),
        craft(b"[[2,1,0,%d,20,0,0]]" % len(BOMB), BOMB),
        craft(b"[[2,1,0,%d,0,0,0]]" % len(BOMB), BOMB),  # 0 is no limit for zlib
        craft(b"[[2,1,0,%d,%d,0,0]]" % (len(BOMB), 40 * MB + 2), BOMB),
        craft(b"[[2,1,0,%d,%d,0,0]]" % (len(BIG_ROW), 40 * MB + 9), BIG_ROW),
        craft(b"[[2,1,0,%d,9,%d,0]]" % (len(ROW), len(BOMB)), ROW + BOMB),
        craft(b"[[2,1,5,1,1,0,0]]", b"123456"),
        craft(b"[[2,1,-1,1,1,0,0]]", b"1"),
        craft(b"{}"),
        craft(b"[1]"),
        craft(b"[[1,2]]"),
        craft(b'[["2","1","0","1","1","0","0"]]', b"1"),
        craft(b"no json"),
    ],
)
def test_nothing_expands_beyond_what_was_announced(stream):
    def use():
        rows = PreparedRows(stream)
        list(rows.all())

    with pytest.raises(DamagedRowsError):
        use()


# The same as reading the original

EXCEL = make_xlsx(
    Trial=[
        ["id", "height (cm)", "day", "ok", "total", "time", "long"],
        ["P1", 12.5, dt.datetime(2026, 5, 1), True, "=B2*2", dt.time(8, 30), "a" * 900],
        [None] * 7,
        ["P2", 7, dt.datetime(2026, 5, 2, 8, 30), False, None, None, "#N/A"],
        ["P2", 7, dt.datetime(2026, 5, 2, 8, 30), False, None, None, "#N/A"],
        *[[f"Q{n}", n * 1.1, None, None, None, None, "b"] for n in range(450)],
    ]
)
TABLES = [
    ("trial.csv", YIELD),
    ("trial.csv", b"\xef\xbb\xbfa;b\r\n1,5;x\r\n\r\n;;\r\n\"q\nr\";NA;extra\r\n"),
    ("trial.csv", b"a,b\n" + b"".join(b"%d,%d\n" % (n, n % 7) for n in range(700))),
    ("trial.xlsx", EXCEL),
]


@pytest.mark.parametrize("filename, content", TABLES)
def test_the_checks_get_what_the_original_has(lab, filename, content):
    overview = lab.read(content, filename)
    names = [column["name"] for column in overview["inspection"]["columns"]]
    [table] = lab.tables()

    def original():
        return open_table(
            io.BytesIO(content), filename[-4:].strip("."), sheet_name=table.sheet_name,
            header_row=table.header_row,
        )  # fmt: skip

    with original() as source:
        expected = read_table(source, names)
    with original() as source:
        shown = [
            [as_text(value) for value in [*row, *[None] * len(names)][: len(names)]]
            for row in islice(data_rows(source), 100)
        ]
    with lab.env.app.state.storage.open(table.rows_key) as stream:
        found = read_table(
            Table(None, names, PreparedRows(stream).all(), fixed_width=False), names
        )
    assert found.numbers == expected.numbers
    for column, other in zip(found.columns, expected.columns, strict=True):
        assert (column.kind, column.values, column.problems, column.texts) == (
            other.kind, other.values, other.problems, other.texts,
        )  # fmt: skip
        for value, before in zip(column.originals, other.originals, strict=True):
            assert same(value, before) or (is_blank(value) and is_blank(before))
    rows = lab.rows(overview["dataset"], pageSize=100)["items"]
    assert rows == [[v and (v[:500] + "…" * (len(v) > 500)) for v in r] for r in shown]


def test_the_server_never_opens_an_original_again(lab, monkeypatch):
    lab.plan()
    ref = lab.ready()

    def fail(*_, **__):
        raise AssertionError("The server read an original")

    opened = []
    real = LocalOriginalStorage.open
    monkeypatch.setattr(
        LocalOriginalStorage, "open", lambda s, key: opened.append(key) or real(s, key)
    )
    for name in ("open_table", "read_apart"):
        monkeypatch.setattr(service_module, name, fail)
    monkeypatch.setattr("openpyxl.load_workbook", fail)
    assert lab.of(ref)["inspection"]["preview"]
    assert lab.rows(ref)["items"]
    results = lab.finished(ref)
    assert results["run"]["status"] == "completed"
    assert any(lab.affected(finding)["rows"] for finding in results["findings"])
    assert opened and all("/rows/" in key for key in opened)


def test_data_can_be_used_even_if_the_original_is_gone(lab):
    ref = lab.dataset(YIELD)
    for path in set(lab.env.stored_files()) - set(lab.copies()):
        path.chmod(0o600)
        path.unlink()
    assert lab.original(ref).status_code == 404
    assert len(lab.rows(ref)["items"]) == 4
    assert lab.finished(ref, "general")["run"]["status"] == "completed"


# Answers of limited size


def test_only_the_first_affected_rows_are_shown(lab):
    content = b"plot,h\n" + b"".join(b"P%d,\n" % n for n in range(1000))
    [finding, *_] = lab.finished(lab.dataset(content), "general")["findings"]
    assert finding["rows"] == list(range(2, 1002))  # it still knows all of them
    shown = lab.affected(finding)["rows"]
    assert MAX_AFFECTED_ROWS == 200
    assert [row["number"] for row in shown] == list(range(2, 202))
    assert shown[-1]["values"] == ["P199", None]


def test_only_the_view_of_a_long_text_is_cut(lab):
    texts = ["a" * 500, "b" * 501, "c" * 5000 + "1", "c" * 5000 + "2"]
    content = "n,note\n" + "".join(f"{n},{text}\n" for n, text in enumerate(texts))
    ref = lab.dataset(content.encode())
    expected = ["a" * 500, "b" * 500 + "…", "c" * 500 + "…", "c" * 500 + "…"]
    assert [row[1] for row in lab.rows(ref)["items"]] == expected
    assert [row[1] for row in lab.of(ref)["inspection"]["preview"]] == expected
    # The checks see that the last two differ.
    assert lab.of(ref)["inspection"]["columns"][1]["unique"] == 4
    assert lab.original(ref).content == content.encode()


def test_one_person_can_open_only_so_many_tables_at_once(lab, monkeypatch):
    ref = lab.dataset(YIELD)
    with lab.sessions() as session:
        session.add(ProjectMember(project_id=lab.env.project_id, user_id="bob"))
        session.commit()
    arrived, leave = threading.Semaphore(0), threading.Event()
    real = PreparedRows.shown

    def slow(self, *args):
        arrived.release()
        assert leave.wait(20)
        return real(self, *args)

    url = f"/api/v1{lab.path}/{ref['datasetId']}/versions/1"
    answers = []

    def get(path="/rows", **options):
        answers.append(lab.env.client.get(url + path, **options))
        return answers[-1]

    with monkeypatch.context() as patch:
        patch.setattr(PreparedRows, "shown", slow)
        threads = [
            threading.Thread(target=get, args=(path,)) for path in ("/rows", "", "/rows")
        ]
        for thread in threads:
            thread.start()
        for _ in threads:
            assert arrived.acquire(timeout=20)
        for path in ("/rows", ""):
            refused = get(path)
            assert refused.status_code == 429
            assert refused.json() == {
                "code": "unavailable",
                "message": "You are opening too many tables at the same time. Try again.",
            }
        assert lab.versions()  # everything else still works
        other = threading.Thread(target=get, kwargs={"headers": BOB})
        other.start()
        assert arrived.acquire(timeout=20)  # someone else is not held up
        leave.set()
        for thread in (*threads, other):
            thread.join(20)
    assert sorted(a.status_code for a in answers) == [200] * 4 + [429] * 2
    for _ in range(5):  # they are counted down again, also after an error
        assert get().status_code == 200
        assert get("9/rows").status_code == 404
    assert not lab.env.app.state.reads._counts


# Published only when complete


def test_nothing_is_kept_of_a_file_that_was_refused(make_env):
    lab = Prepared(make_env(max_dataset_cells=1000, max_prepared_dataset_bytes=14_000))
    many = b"a\n" + b"1\n" * 1001
    long = b"a\n" + b"".join(b"%d %s\n" % (n, b"x" * 400) for n in range(40))
    messages = [
        (many, "The table has more than 1000 cells."),
        (long, "The table holds too much text. Split it into smaller files."),
        (b"only,a\n", NO_TABLE),
    ]
    for number, (content, message) in enumerate(messages):
        overview = lab.read(content, name=f"Data {number}")
        assert overview["dataset"]["status"] == "failed"
        assert overview["inspectionError"] == message
        assert lab.copies() == []
        assert lab.count(Dataset) == 0


def broken_reader(result):
    def run(stream, request, rows=None):
        found = read_here(stream, request, rows)
        if request["task"] == "table":
            result(rows)
        return found

    return run


@pytest.mark.parametrize(
    "damage",
    [
        lambda rows: (rows.seek(0), rows.truncate()),
        lambda rows: rows.truncate(rows.tell() - 1),
        lambda rows: rows.write(b"more"),
        lambda rows: (rows.seek(0), rows.truncate(), rows.write(write([]).getvalue())),
    ],
    ids=["empty", "short", "long", "other"],
)
def test_an_incomplete_copy_is_never_published(lab, monkeypatch, damage):
    """Whatever the other process says."""
    monkeypatch.setattr(isolation, "_run", broken_reader(damage))
    overview = lab.read()
    assert overview["dataset"]["status"] == "failed"
    assert overview["inspectionError"] == DAMAGED
    assert lab.copies() == []
    assert lab.count(Dataset) == 0


def test_a_copy_has_its_name_only_when_it_is_complete(lab, monkeypatch):
    seen = []

    def look(rows):
        seen.append([path.suffix for path in lab.copies()])

    monkeypatch.setattr(isolation, "_run", broken_reader(look))
    lab.read()
    assert seen == [[".part"]]
    [copy] = lab.copies()
    assert copy.suffix == ".rows"
    lab.assert_consistent(1)
    with pytest.raises(PermissionError):  # nobody writes to it by accident
        copy.open("wb")


def test_an_error_while_publishing_or_saving_leaves_nothing(lab, monkeypatch):
    def fail(*_, **__):
        raise OSError("disk full")

    for number, (target, name) in enumerate(
        [("app.ingestion.storage.os", "fsync"), (UsageLimits, "add_rows")]
    ):
        ref = lab.register(f"Data {number}")
        with monkeypatch.context() as patch:
            patch.setattr(
                f"{target}.{name}" if isinstance(target, str) else target,
                *([fail] if isinstance(target, str) else [name, fail]),
            )
            lab.work()
        assert lab.of(ref)["dataset"]["status"] == "failed"
        assert lab.copies() == []
        assert lab.count(Dataset) == 0


# Interrupted


def stop_at(patch, step):
    """Stop the server at some point of the preparation."""

    def stop(*_, **__):
        raise Stopped

    if step == "reading":
        patch.setattr(isolation, "_run", broken_reader(stop))
    elif step == "publishing":
        patch.setattr("app.ingestion.storage.Draft.publish", stop)
    elif step == "saving":
        patch.setattr(versions_module.DatasetVersionService, "_save", stop)
    else:  # after it was saved
        patch.setattr(versions_module.DatasetVersionService, "_discard_leftovers", stop)
    # A server that is gone doesn't clean up.
    patch.setattr("app.ingestion.storage._delete", stop)


@pytest.mark.parametrize("step", ["reading", "publishing", "saving", "cleaning"])
def test_an_interrupted_preparation_is_done_again(lab, monkeypatch, step):
    ref = lab.register()
    with monkeypatch.context() as patch:
        stop_at(patch, step)
        with pytest.raises(Stopped):
            lab.work()
    assert len(lab.copies()) == 1  # left behind
    lab.expire_leases()
    lab.work()
    assert lab.of(ref)["dataset"]["status"] == "processed"
    lab.assert_consistent(1)
    assert lab.count(Dataset) == 1
    assert lab.stored_bytes() == lab.on_disk()
    assert ("dataset_registered", "Yield v1") in lab.activity()


@pytest.mark.parametrize("step", ["reading", "saving"])
def test_what_is_never_finished_leaves_nothing(lab, monkeypatch, step):
    ref = lab.register()
    for _ in range(3):
        with monkeypatch.context() as patch:
            stop_at(patch, step)
            with pytest.raises(Stopped):
                lab.work()
        lab.expire_leases()
    assert lab.copies()
    lab.work()  # it gives up
    assert lab.of(ref)["dataset"]["status"] == "failed"
    clean_up(lab)
    assert lab.copies() == []
    assert lab.of(ref)["dataset"]["status"] == "failed"
    assert lab.stored_bytes() == lab.on_disk() == len(YIELD)


def clean_up(lab):
    """The daily cleanup, and the jobs that it adds."""
    with lab.sessions() as session:
        cleanup.clean_up(session, lab.env.app.state.jobs)
    lab.work()


def test_a_file_in_use_is_deleted_later(lab, monkeypatch):
    """Windows can't delete a file that another process still has open."""
    ref = lab.register()
    with monkeypatch.context() as patch:
        stop_at(patch, "saving")
        with pytest.raises(Stopped):
            lab.work()
    lab.expire_leases()

    def in_use(*_):
        raise PermissionError

    with monkeypatch.context() as patch:
        patch.setattr(LocalOriginalStorage, "discard_others", in_use)
        lab.work()
    assert lab.of(ref)["dataset"]["status"] == "processed"  # it can be used at once
    assert len(lab.copies()) == 2
    clean_up(lab)
    assert lab.of(ref)["dataset"]["status"] == "processed"
    lab.assert_consistent(1)


def test_two_servers_with_the_same_job_save_it_once(lab, monkeypatch):
    """The first one was only frozen, and goes on after another has taken over."""
    ref = lab.register()
    both = threading.Barrier(2, timeout=20)
    monkeypatch.setattr(isolation, "_run", broken_reader(lambda _: both.wait()))
    with lab.sessions() as session:
        payload = session.scalar(select(Job.payload))
    run = lab.env.app.state.jobs.kinds["process_dataset_version"].run
    saved = []
    real = versions_module.DatasetVersionService._save
    monkeypatch.setattr(
        versions_module.DatasetVersionService,
        "_save",
        lambda *args: saved.append(real(*args)) or saved[-1],
    )

    def work():
        try:
            with lab.sessions() as session:
                run(session, payload)
        except OSError:
            pass  # Windows: the other one's file was in use

    at_once(2, work)
    monkeypatch.undo()
    assert saved.count(True) == 1
    assert lab.of(ref)["dataset"]["status"] == "processed"
    assert lab.count(Dataset) == 1
    lab.work()
    clean_up(lab)
    lab.assert_consistent(1)
    assert lab.stored_bytes() == lab.on_disk()


# Deleted meanwhile


@pytest.mark.parametrize("step", ["reading", "saving"])
@pytest.mark.parametrize("files_first", [True, False])
def test_a_project_deleted_during_the_preparation(lab, monkeypatch, step, files_first):
    lab.register()

    def delete(*_):
        lab.delete()
        if files_first:  # by another worker, before this one goes on
            for path in lab.copies():
                if path.suffix == ".rows":
                    lab.env.app.state.storage.discard_folder(str(lab.env.project_id))

    if step == "reading":
        monkeypatch.setattr(isolation, "_run", broken_reader(delete))
    else:
        real = versions_module.DatasetVersionService._save
        monkeypatch.setattr(
            versions_module.DatasetVersionService,
            "_save",
            lambda *args: delete() or real(*args),
        )
    lab.work()
    clean_up(lab)
    assert lab.env.stored_files() == []
    assert not (lab.env.settings.storage_dir / str(lab.env.project_id)).exists()
    assert lab.count(Dataset) == lab.count(DatasetVersion) == lab.stored_bytes() == 0


def test_a_server_that_stopped_after_the_project_was_deleted(lab, monkeypatch):
    """The folder is made again after its deletion, and nothing refers to it."""
    lab.register()
    lab.delete()
    with lab.sessions() as session:
        jobs = {job.kind: job for job in session.scalars(select(Job))}
        payload = jobs["process_dataset_version"].payload
        session.delete(jobs["process_dataset_version"])
        session.commit()
    lab.work()
    assert not (lab.env.settings.storage_dir / payload["project_id"]).exists()
    version_id = uuid.UUID(payload["version_id"])
    key = f"{service_module.rows_folder(lab.env.project_id, version_id)}/a.rows"
    lab.env.app.state.storage.save(key, io.BytesIO(b"left"))
    with lab.sessions() as session:
        lab.env.app.state.jobs.add(session, "process_dataset_version", payload)
        session.commit()
    lab.work()
    assert not (lab.env.settings.storage_dir / payload["project_id"]).exists()


def test_deleting_a_project_gives_its_storage_back(lab):
    lab.dataset(YIELD)
    lab.assert_consistent(1)
    assert lab.stored_bytes() == lab.on_disk() > len(YIELD)
    lab.delete()
    assert lab.stored_bytes() == 0
    lab.work()
    assert lab.env.stored_files() == []


# Storage


def test_copies_count_as_storage(lab):
    lab.dataset(YIELD, name="One")
    lab.dataset(EXCEL, name="Two", filename="trial.xlsx")
    lab.assert_consistent(2)
    assert lab.stored_bytes() == lab.stored_bytes(None) == lab.on_disk()
    assert lab.stored_bytes("bob") == 0


@pytest.mark.parametrize("whose", ["max_storage_bytes_per_user", "max_storage_bytes"])
def test_a_copy_must_fit(lab, whose):
    content = b"n\n" + b"".join(b"%d\n" % (n * 7919 % 1000) for n in range(2000))
    ref = lab.register(content=content)
    setattr(lab.env.settings, whose, len(content) + 10)
    lab.work()
    overview = lab.of(ref)
    assert overview["dataset"]["status"] == "failed"
    assert ("not enough storage" in overview["inspectionError"]) == ("user" in whose)
    assert lab.copies() == []
    assert lab.stored_bytes() == lab.on_disk() == len(content)
    # It fits as soon as there is room.
    setattr(lab.env.settings, whose, 100_000)
    assert lab.read(content, name="Again")["dataset"]["status"] == "processed"
    lab.assert_consistent(1)


def test_storage_is_never_exceeded_at_the_same_moment(lab, monkeypatch):
    """Uploads and preparations together, by several workers."""
    monkeypatch.setattr(UsageLimits, "check_upload", lambda *_: None)
    content = b"n\n" + b"".join(b"%d\n" % (n * 7919 % 1000) for n in range(500))
    size = lab.read(content, name="First") and lab.stored_bytes()
    limit = lab.env.settings.max_storage_bytes_per_user = size * 4 + 100
    refs = [lab.register(f"Data {n}", content) for n in range(3)]
    kind = lab.env.app.state.jobs.kinds["process_dataset_version"]
    with lab.sessions() as session:
        payloads = session.scalars(select(Job.payload).filter_by(status="queued")).all()
    assert len(payloads) == 3

    def prepare(payload):
        with lab.sessions() as session:
            kind.run(session, payload)

    def upload(number):
        url = f"/api/v1{lab.path}"
        fields = {"name": f"More {number}", "experimentId": lab.experiment_id}
        files = {"file": ("a.csv", content)}
        code = lab.env.client.post(url, files=files, data=fields).status_code
        assert code in (201, 409)

    actions = [lambda p=p: prepare(p) for p in payloads]
    actions += [lambda n=n: upload(n) for n in range(4)]
    waiting = iter(actions)
    lock = threading.Lock()

    def next_action():
        with lock:
            action = next(waiting)
        action()

    at_once(len(actions), next_action)
    assert lab.stored_bytes() == lab.on_disk() <= limit
    lab.work()
    assert lab.stored_bytes() == lab.on_disk() <= limit
    lab.assert_consistent(sum(t.rows_key is not None for t in lab.tables()))
    statuses = {lab.of(ref)["dataset"]["status"] for ref in refs}
    assert statuses <= {"processed", "failed"}


# Missing, damaged, or from before there were copies


def damage(lab, how):
    [copy] = lab.copies()
    copy.chmod(0o600)
    if how == "missing":
        copy.unlink()
    elif how == "short":
        copy.write_bytes(copy.read_bytes()[:-3])
    elif how == "changed":
        data = bytearray(copy.read_bytes())
        data[10] ^= 0xFF
        copy.write_bytes(data)
    else:  # an older dataset
        copy.unlink()
        with lab.sessions() as session:
            [table] = session.scalars(select(Dataset))
            table.rows_key = table.rows_bytes = None
            [version] = session.scalars(select(DatasetVersion))
            payload = {
                "version_id": str(version.id), "project_id": str(table.project_id),
            }  # fmt: skip
            lab.env.app.state.jobs.add(session, "process_dataset_version", payload)
            session.commit()


@pytest.mark.parametrize("how", ["missing", "short", "changed", "older"])
def test_a_lost_copy_is_made_again_from_the_original(lab, how):
    before = lab.read()
    ref = before["dataset"]
    rows = lab.rows(ref)
    damage(lab, how)

    assert lab.rows(ref, 409) == {"code": "invalid", "message": PREPARING}
    overview = lab.of(ref)
    assert overview["dataset"]["status"] == "processed"
    assert overview["inspectionError"] == PREPARING
    lab.work()
    assert lab.rows(ref) == rows
    assert lab.of(ref) == before
    lab.assert_consistent(1)
    assert lab.stored_bytes() == lab.on_disk()
    assert lab.count(Dataset) == 1


def test_a_lost_copy_is_noticed_once(lab):
    ref = lab.dataset(YIELD)
    damage(lab, "short")
    lab.env.app.state.reads._limit = 100
    url = f"/api/v1{lab.path}/{ref['datasetId']}/versions/1/rows"
    codes = at_once(6, lambda: lab.env.client.get(url).status_code)
    assert codes == [409] * 6
    with lab.sessions() as session:
        waiting = select(func.count()).select_from(Job).filter_by(status="queued")
        assert session.scalar(waiting) == 1


def test_a_run_without_a_copy_fails_and_can_be_repeated(lab):
    ref = lab.dataset(YIELD)
    run = lab.start(ref, "general")
    damage(lab, "missing")
    lab.work()
    details = lab.run(run)
    assert (details["status"], details["failureReason"]) == ("failed", PREPARING)
    assert lab.finished(ref, "general")["run"]["status"] == "completed"


@pytest.mark.parametrize("how", ["gone", "altered"])
def test_a_copy_that_cannot_be_made_again_says_why(lab, how):
    ref = lab.dataset(YIELD)
    damage(lab, "missing")
    [original] = lab.env.stored_files()
    original.chmod(0o600)
    original.unlink() if how == "gone" else original.write_bytes(CSV)
    lab.rows(ref, 409)
    lab.work()
    message = DAMAGED if how == "gone" else "The original file has changed."
    assert lab.rows(ref, 409)["message"] == message
    assert lab.of(ref)["inspectionError"] == message
    assert lab.of(ref)["dataset"]["status"] == "processed"  # its runs stay valid
    assert lab.copies() == []
    assert not lab.worker.run_next()  # it is not tried again and again


def test_storage_that_was_only_unavailable_for_a_while(lab):
    before = lab.read()
    ref = before["dataset"]
    storage = lab.env.settings.storage_dir
    away = storage.with_name("away")
    storage.rename(away)
    lab.rows(ref, 409)
    lab.work()
    clean_up(lab)
    assert lab.rows(ref, 409)["message"] == DAMAGED
    assert lab.env.stored_files() == []
    shutil.rmtree(storage)  # empty folders
    away.rename(storage)
    clean_up(lab)
    assert lab.of(ref) == before
    lab.assert_consistent(1)


def test_making_it_again_is_not_refused_for_lack_of_storage(lab):
    ref = lab.dataset(YIELD)
    damage(lab, "older")
    lab.env.settings.max_storage_bytes_per_user = 1
    lab.work()
    assert lab.rows(ref)["items"]
    assert lab.stored_bytes() == lab.on_disk()


# With a real process


@pytest.mark.real_process
def test_with_a_real_process(lab):
    for number, (filename, content) in enumerate(TABLES):
        overview = lab.read(content, filename, name=f"Data {number}")
        assert overview["dataset"]["status"] == "processed"
        page = lab.rows(overview["dataset"], pageSize=100)
        assert page["total"] == overview["inspection"]["rowCount"]
        assert page["items"][:15] == overview["inspection"]["preview"]
    lab.assert_consistent(len(TABLES))


@pytest.mark.real_process
def test_a_process_that_is_stopped_leaves_no_file(make_env, monkeypatch):
    lab = Prepared(make_env(max_file_processing_seconds=2))
    slow = (
        "import os, time; os.write(2, b'half a file' * 1000); time.sleep(30)"
    )
    start = isolation._START
    real = isolation._run

    def run(stream, request, rows):
        monkeypatch.setattr(isolation, "_START", slow if rows else start)
        return real(stream, request, rows)

    monkeypatch.setattr(isolation, "_run", run)
    overview = lab.read()
    assert "took longer than 2 seconds" in overview["inspectionError"]
    assert lab.copies() == []


@pytest.mark.real_process
def test_what_a_library_prints_is_not_among_the_rows(tmp_path, monkeypatch):
    monkeypatch.setattr(
        isolation,
        "_START",
        "import sys; sys.path.insert(0, sys.argv[1]);"
        " from app.ingestion import reader; real = reader.TASKS['table'];"
        " reader.TASKS['table'] = lambda *a, **o: (print('secret', flush=True),"
        " print('secret', file=sys.stderr, flush=True), real(*a, **o))[-1];"
        " reader.main()",
    )
    (tmp_path / "a.csv").write_bytes(CSV)
    with (tmp_path / "a.csv").open("rb") as original, (tmp_path / "r").open("x+b") as rows:
        isolation.read_apart(
            "table", original, Settings(_env_file=None), rows=rows,
            file_type="csv", sheet_name=None, header_row=None,
        )  # fmt: skip
        assert list(PreparedRows(rows).all()) == [(2, ["P1", "12.5"]), (3, ["P2"])]
        rows.seek(0)
        assert b"secret" not in rows.read()


def test_the_limits_that_were_agreed():
    settings = Settings(_env_file=None)
    assert settings.max_prepared_dataset_bytes == 200 * MB
    assert settings.max_simultaneous_reads_per_user == 3
