import datetime as dt
import hashlib
import io
import logging
import uuid

import pytest
from openpyxl import Workbook
from sqlalchemy import text

from app.database.models import ColumnMapping, ColumnRole
from app.dataset.inspection import ColumnProfile
from app.dataset.preparation import Change, ChangeCode, PreparedKind, Problem, prepare
from app.dataset.reading import FORMULA_WITHOUT_RESULT, open_table
from app.dataset.values import Kind, classify, parse_date, parse_number
from test_mapping import assert_error, lab  # noqa: F401  (lab is a fixture)

DATASET_ID = uuid.uuid4()
VARIABLE, TIMESTAMP = ColumnRole.VARIABLE, ColumnRole.TIMESTAMP


def build(content, *roles, file_type="csv"):
    """Prepare a table whose columns have the given confirmed roles."""
    columns = []
    for position, role in enumerate(roles, start=1):
        profile = ColumnProfile(
            position=position, name=f"c{position}", possible_unit=None,
            blank_count=0, value_counts={},
        )
        mapping = role and ColumnMapping(
            column_position=position, role=role, variable_name=None, unit=None
        )
        columns.append((profile, mapping))
    if isinstance(content, str):
        content = content.encode()
    with open_table(
        io.BytesIO(content), file_type, sheet_name=None, header_row=1
    ) as table:
        return prepare(DATASET_ID, table, columns)


def build_column(role, *values):
    """Prepare one column, beside an ID column that keeps every row."""
    lines = "".join(f'"{value}",x\n' for value in values)
    copy = build("a,id\n" + lines, role, None)
    return copy.columns[0], {
        c.code: c.rows for c in copy.changes if c.column_position == 1
    }


def xlsx(*rows):
    workbook = Workbook()
    for row in rows:
        workbook.active.append(row)
    buffer = io.BytesIO()
    workbook.save(buffer)
    return buffer.getvalue()


# Numbers


def test_numbers_are_converted_and_recorded():
    column, changes = build_column(VARIABLE, "12.5", " 7 ", "-1e3", "", "007")
    assert column.kind is PreparedKind.NUMBER
    assert column.values == [12.5, 7, -1000.0, None, 7]
    assert column.originals == ["12.5", " 7 ", "-1e3", "", "007"]
    assert column.problems == {}
    assert changes == {
        ChangeCode.TEXT_TO_NUMBER: [2, 3, 4, 6],
        ChangeCode.BLANK_TO_MISSING: [5],
    }


def test_unconvertible_numbers_are_kept_as_problems_not_blanks():
    column, changes = build_column(
        VARIABLE, "1", "2", "3", "4", "5", "12,5", "<0.1", "NA", "1e999"
    )
    assert column.values == [1, 2, 3, 4, 5, None, None, None, None]
    assert column.problems == {
        5: Problem.COMMA_NUMBER,
        6: Problem.NOT_A_NUMBER,
        7: Problem.NOT_A_NUMBER,
        8: Problem.NOT_A_NUMBER,
    }
    assert column.originals[5:] == ["12,5", "<0.1", "NA", "1e999"]
    assert changes == {ChangeCode.TEXT_TO_NUMBER: [2, 3, 4, 5, 6]}


def test_text_variables_stay_as_written():
    column, changes = build_column(VARIABLE, "red", "None", "3", "Red ")
    assert column.kind is PreparedKind.AS_WRITTEN
    assert column.values == ["red", "None", "3", "Red "]
    assert (column.problems, changes) == ({}, {})


@pytest.mark.parametrize("role", [None, ColumnRole.SAMPLE_ID, ColumnRole.GROUP])
def test_other_columns_are_never_converted(role):
    column, changes = build_column(role, "007", "2026-01-02", "Control ", "12,5")
    assert column.kind is PreparedKind.AS_WRITTEN
    assert column.values == column.originals == ["007", "2026-01-02", "Control ", "12,5"]
    assert (column.problems, changes) == ({}, {})


# Dates


def test_unclear_dates_follow_the_clear_ones():
    column, changes = build_column(TIMESTAMP, "03/04/2026", "25/04/2026", "05/05/2026")
    assert column.kind is PreparedKind.DATE
    assert column.values == [
        dt.datetime(2026, 4, 3), dt.datetime(2026, 4, 25), dt.datetime(2026, 5, 5)
    ]
    assert changes == {
        ChangeCode.TEXT_TO_DATE: [2, 3, 4],
        ChangeCode.DATE_ORDER_APPLIED: [2],
    }
    column, _ = build_column(TIMESTAMP, "03/04/2026", "04/25/2026")
    assert column.values[0] == dt.datetime(2026, 3, 4)


@pytest.mark.parametrize("others", [[], ["25/04/2026", "04/25/2026"]])
def test_unclear_dates_without_an_agreed_order_are_problems(others):
    column, _ = build_column(TIMESTAMP, "03/04/2026", *others)
    assert column.values[0] is None
    assert column.problems == {0: Problem.AMBIGUOUS_DATE}
    assert all(column.values[1:])


def test_short_years_and_invalid_dates():
    column, changes = build_column(
        TIMESTAMP, "25/12/68", "25/12/69", "2026-02-30", "week 3", "2026-01-02 25:00"
    )
    assert column.values[:2] == [dt.datetime(2068, 12, 25), dt.datetime(1969, 12, 25)]
    assert column.values[2:] == [None] * 3
    assert column.problems == dict.fromkeys([2, 3, 4], Problem.NOT_A_DATE)
    assert changes[ChangeCode.SHORT_YEAR_EXPANDED] == [2, 3]


def test_time_zones_are_not_mixed():
    column, _ = build_column(
        TIMESTAMP, "2026-01-02 10:00", "2026-01-02T10:00Z", "2026-01-02T10:00+05:30"
    )
    assert column.problems == dict.fromkeys([1, 2], Problem.MIXED_TIME_ZONES)
    column, _ = build_column(TIMESTAMP, "2026-01-02T10:00Z", "2026-01-02T10:00+05:30")
    assert column.problems == {}
    assert column.values[0] > column.values[1]


def test_timestamps_that_are_not_dates_stay_as_written():
    column, _ = build_column(TIMESTAMP, "1", "2", "3")
    assert (column.kind, column.values) == (PreparedKind.AS_WRITTEN, ["1", "2", "3"])


@pytest.mark.parametrize(
    "written, expected",
    [
        ("2026-3-4", (2026, 3, 4)),
        ("4 Mar 2026", (2026, 3, 4)),
        ("25.12.2026", (2026, 12, 25)),
        ("2026-03-04 1:05 PM", (2026, 3, 4, 13, 5)),
        ("2026-03-04 12:00 am", (2026, 3, 4, 0, 0)),
        ("2026-03-04T10:11:12.5", (2026, 3, 4, 10, 11, 12, 500000)),
        ("2026-03-04 13:00 PM", None),
        ("2026-03-04 10:60", None),
        ("2026-03-04T10:00+99:00", None),
        ("03/04/2026", None),
    ],
)
def test_parse_date(written, expected):
    assert classify(written)[0] is Kind.DATE
    parsed = parse_date(written, day_first=None)
    assert (parsed and parsed.value) == (expected and dt.datetime(*expected))


def test_long_whole_numbers_keep_every_digit():
    assert parse_number("12345678901234567890") == 12345678901234567890


# Rows and columns


def test_rows_keep_their_original_numbers():
    copy = build("a,b\n1,x\n\n2\n , \n3,y\n\n\n", VARIABLE, None)
    assert copy.row_numbers == [2, 4, 6]
    assert copy.columns[0].values == [1, 2, 3]
    assert copy.columns[1].values == ["x", None, "y"]
    assert copy.changes[:2] == [
        Change(ChangeCode.BLANK_ROWS_SKIPPED, None, [3, 5]),
        Change(ChangeCode.SHORT_ROWS_FILLED, None, [4]),
    ]


def test_ignored_columns_are_left_out():
    copy = build("a,b,c\n1,2,3\n", VARIABLE, ColumnRole.IGNORED, None)
    assert [c.position for c in copy.columns] == [1, 3]
    assert copy.columns[1].values == ["3"]
    assert Change(ChangeCode.COLUMN_LEFT_OUT, 2, []) in copy.changes


def test_a_table_without_rows():
    copy = build("a,b\n", VARIABLE, TIMESTAMP)
    assert (copy.row_numbers, copy.changes) == ([], [])
    assert [c.values for c in copy.columns] == [[], []]


def test_excel_values_keep_their_types():
    day = dt.datetime(2026, 4, 3)
    content = xlsx(
        ["n", "d", "f"], [1.5, day, "=1+1"], ["2", "2026-04-04", 5], [True, None, 6]
    )
    copy = build(content, VARIABLE, TIMESTAMP, VARIABLE, file_type="xlsx")
    numbers, dates, formulas = copy.columns
    assert numbers.values == [1.5, 2, None]
    assert numbers.problems == {2: Problem.NOT_A_NUMBER}
    assert dates.values == [day, dt.datetime(2026, 4, 4), None]
    assert dates.problems == {}  # simply blank
    assert formulas.values == [None, 5, 6]
    assert formulas.problems == {0: Problem.FORMULA_WITHOUT_RESULT}
    assert formulas.originals[0] is FORMULA_WITHOUT_RESULT
    # Only values that were text count as changed.
    assert {(c.code, c.column_position): c.rows for c in copy.changes} == {
        (ChangeCode.TEXT_TO_NUMBER, 1): [3],
        (ChangeCode.TEXT_TO_DATE, 2): [3],
    }


# Endpoint

CSV = b"Plant ID,Date,Height,Notes\n007,03/04/2026,12.5,ok\n\n008,25/04/2026,tall,\n"
COLUMNS = [
    {"position": 1, "role": "sample_id"},
    {"position": 2, "role": "timestamp"},
    {"position": 3, "role": "variable", "variable": "Height", "unit": "cm"},
    {"position": 4, "role": "ignored"},
]


@pytest.fixture
def prepared(lab):  # noqa: F811
    lab.activate(variables=[{"name": "Height", "unit": "mm"}])
    lab.dataset_id = lab.register(CSV)
    lab.url = f"{lab.base}/datasets/{lab.dataset_id}/working-copy"
    return lab


def database_rows(lab):  # noqa: F811
    with lab.env.app.state.engine.connect() as connection:
        tables = connection.execute(
            text("SELECT name FROM sqlite_master WHERE type = 'table'")
        ).scalars()
        return {
            name: connection.execute(text(f'SELECT * FROM "{name}"')).all()
            for name in list(tables)
        }


def test_working_copy_endpoint(prepared):
    # One Height of two is a number, which is not a majority.
    prepared.save(prepared.dataset_id, COLUMNS)
    body = prepared.client.get(prepared.url).json()
    assert body["dataset_id"] == prepared.dataset_id
    assert body["row_count"] == 2
    assert [(c["position"], c["role"], c["kind"]) for c in body["columns"]] == [
        (1, "sample_id", "as_written"),
        (2, "timestamp", "date"),
        (3, "variable", "as_written"),
    ]
    assert body["columns"][2]["unit"] == "cm"
    assert body["rows"] == [
        {
            "row_number": 2,
            "originals": ["007", "03/04/2026", "12.5"],
            "values": ["007", "2026-04-03T00:00:00", "12.5"],
        },
        {
            "row_number": 4,
            "originals": ["008", "25/04/2026", "tall"],
            "values": ["008", "2026-04-25T00:00:00", "tall"],
        },
    ]
    changes = {
        (c["code"], c["column_position"]): (c["row_count"], c["first_rows"])
        for c in body["changes"]
    }
    assert changes == {
        ("blank_rows_skipped", None): (1, [3]),
        ("text_to_date", 2): (2, [2, 4]),
        ("date_order_applied", 2): (1, [2]),
        ("column_left_out", 4): (0, []),
    }
    assert all(c["message"] for c in body["changes"])


def test_endpoint_summarises_long_lists(lab):  # noqa: F811
    lab.activate(variables=[{"name": "Height"}])
    rows = "1\n" * 30 + "bad\n" * 15 + "x" * 600 + "\n"
    dataset_id = lab.register(f"Height\n{rows}".encode())
    lab.save(dataset_id, [{"position": 1, "role": "variable", "variable": "Height"}])
    url = f"{lab.base}/datasets/{dataset_id}/working-copy"
    body = lab.client.get(url, params={"rows": 100}).json()
    [problem] = body["problems"]
    assert problem["code"] == "not_a_number"
    assert (problem["row_count"], problem["first_rows"]) == (16, list(range(32, 42)))
    assert body["has_shortened_text"] is True
    assert len(body["rows"][-1]["originals"][0]) == 500
    short = lab.client.get(url, params={"rows": 1}).json()
    assert (len(short["rows"]), short["row_count"]) == (1, 46)
    assert short["has_shortened_text"] is False
    for rows in (0, 101):
        assert lab.client.get(url, params={"rows": rows}).status_code == 422


def test_unconfirmed_and_outdated_columns_are_not_converted(prepared):
    def kinds():
        body = prepared.client.get(prepared.url).json()
        return [(c["role"], c["kind"]) for c in body["columns"]]

    assert kinds() == [(None, "as_written")] * 4  # suggestions do not count
    content = b"Height\n1\n2\n"
    prepared.dataset_id = prepared.register(content)
    prepared.url = f"{prepared.base}/datasets/{prepared.dataset_id}/working-copy"
    prepared.save(
        prepared.dataset_id,
        [{"position": 1, "role": "variable", "variable": "Height", "unit": "mm"}],
    )
    assert kinds() == [("variable", "number")]
    prepared.activate(variables=[{"name": "Light"}])
    assert kinds() == [(None, "as_written")]


def test_nothing_is_saved_and_the_original_is_unchanged(prepared):
    prepared.save(prepared.dataset_id, COLUMNS)

    def state():
        return {
            path: (hashlib.sha256(path.read_bytes()).hexdigest(), path.stat().st_mtime_ns)
            for path in prepared.env.stored_files()
        }

    files, rows = state(), database_rows(prepared)
    first = prepared.client.get(prepared.url)
    assert first.status_code == 200
    assert prepared.client.get(prepared.url).json() == first.json()
    assert (state(), database_rows(prepared)) == (files, rows)
    assert hashlib.sha256(CSV).hexdigest() in {checksum for checksum, _ in files.values()}


def test_access_and_isolation(prepared, other_project):
    foreign = f"/api/projects/{other_project}/datasets/{prepared.dataset_id}/working-copy"
    unknown = f"{prepared.base}/datasets/{uuid.uuid4()}/working-copy"
    for url in (foreign, unknown):
        assert_error(prepared.client.get(url), 404, "dataset_not_found")
    for user, status in (("mallory", 403), ("", 401)):
        response = prepared.client.get(prepared.url, headers={"X-User-Id": user})
        assert response.status_code == status


def test_a_missing_original_gives_a_clear_error(prepared):
    for path in prepared.env.stored_files():
        path.chmod(0o600)  # originals are stored read-only
        path.unlink()
    response = prepared.client.get(prepared.url)
    assert_error(response, 422, "file_unreadable")
    assert str(prepared.env.settings.storage_dir) not in response.text


def test_logs_do_not_reveal_values(prepared, caplog):
    caplog.set_level(logging.DEBUG, logger="app")
    dataset_id = prepared.register(b"secretname\nsecretvalue\n")
    prepared.client.get(f"{prepared.base}/datasets/{dataset_id}/working-copy")
    assert "Working copy built" in caplog.text
    assert "secret" not in caplog.text
