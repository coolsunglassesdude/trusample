import datetime as dt
import io
import logging
import uuid
import zipfile
from types import SimpleNamespace

import pytest
from conftest import CSV, XLSX_MIME
from openpyxl import Workbook

from app.database.models import Project, ProjectMember
from app.dataset.reading import _has_formulas
from app.dataset.values import Clue, Kind, classify


def make_xlsx(**sheets):
    workbook = Workbook()
    workbook.remove(workbook.active)
    for title, rows in sheets.items():
        sheet = workbook.create_sheet(title)
        for row in rows:
            sheet.append(row)
    buffer = io.BytesIO()
    workbook.save(buffer)
    return buffer.getvalue()


@pytest.fixture
def make_lab(make_env):
    def build(**settings):
        env = make_env(**settings)
        client = env.client

        def upload(content, name="data.csv", project=env.project_id):
            mime = {"csv": "text/csv", "xlsx": XLSX_MIME, "txt": "text/plain"}
            file = (name, content, mime[name.rsplit(".")[-1]])
            return env.upload(file, project=project).json()["accepted"][0]["id"]

        def experiment(project=env.project_id):
            url = f"/api/projects/{project}/experiments"
            return client.post(url, json={"name": "Study"}).json()["id"]

        experiment_id = experiment()
        base = f"/api/projects/{env.project_id}/datasets"

        def register(file_id, **fields):
            body = {"experiment_id": experiment_id, "file_id": file_id, **fields}
            return client.post(base, json=body)

        def inspect(content, name="data.csv", **fields):
            response = register(upload(content, name), **fields)
            assert response.status_code == 201, response.text
            return response.json()

        return SimpleNamespace(
            env=env,
            client=client,
            base=base,
            upload=upload,
            experiment=experiment,
            experiment_id=experiment_id,
            register=register,
            inspect=inspect,
            preview=lambda id, **params: client.get(f"{base}/{id}/preview", params=params),
        )

    return build


@pytest.fixture
def lab(make_lab):
    return make_lab()


def assert_error(response, status, code):
    assert response.status_code == status, response.text
    assert response.json()["detail"]["code"] == code


def findings(dataset):
    return {
        (f["code"], f["column_position"]): (f["count"], f["first_row"])
        for f in dataset["inspection"]["findings"]
    }


def counts(column):
    return {kind: n for kind, n in column["value_counts"].items() if n}


# Registration


def test_register_and_retrieve(lab):
    file_id = lab.upload(CSV)
    response = lab.register(file_id)

    assert response.status_code == 201
    body = response.json()
    assert body["project_id"] == str(lab.env.project_id)
    assert body["experiment_id"] == lab.experiment_id
    assert (body["file"]["id"], body["file"]["version"]) == (file_id, 1)
    assert (body["sheet_name"], body["header_row"]) == (None, 1)
    assert (body["row_count"], body["column_count"], body["finding_count"]) == (2, 2, 0)
    assert body["created_by"] == "alice"
    assert body["created_at"].endswith("Z")
    assert body["inspection"]["columns"] == [
        {
            "position": 1, "name": "plant_id", "possible_unit": None, "blank_count": 0,
            "value_counts": {"number": 0, "date": 0, "time": 0, "boolean": 0, "text": 2},
        },
        {
            "position": 2, "name": "height_cm", "possible_unit": None, "blank_count": 1,
            "value_counts": {"number": 1, "date": 0, "time": 0, "boolean": 0, "text": 0},
        },
    ]
    assert lab.client.get(f"{lab.base}/{body['id']}").json() == body

    summary = {k: v for k, v in body.items() if k != "inspection"}
    assert lab.client.get(lab.base).json() == {"datasets": [summary], "total": 1}


def test_list_is_paged_newest_first(lab):
    file_id = lab.upload(CSV)
    ids = [lab.register(file_id).json()["id"] for _ in range(3)]
    first = lab.client.get(lab.base, params={"limit": 2}).json()
    second = lab.client.get(lab.base, params={"limit": 2, "offset": 2}).json()
    assert [d["id"] for d in first["datasets"] + second["datasets"]] == ids[::-1]
    assert first["total"] == 3


def test_dataset_stays_on_its_file_version_and_revisions_link_back(lab):
    original = lab.inspect(CSV)
    revised_file = lab.upload(CSV + b"P3,9\r\n")

    kept = lab.client.get(f"{lab.base}/{original['id']}").json()
    assert (kept["file"]["version"], kept["row_count"]) == (1, 2)
    assert kept["file"]["newer_version_available"] is True

    revised = lab.register(revised_file, replaces_dataset_id=original["id"]).json()
    assert revised["replaces_dataset_id"] == original["id"]
    assert (revised["file"]["version"], revised["row_count"]) == (2, 3)


def test_only_tables_can_be_datasets(lab):
    file_id = lab.upload(b"Some notes", "notes.txt")
    assert_error(lab.register(file_id), 422, "unsupported_dataset_file")


@pytest.mark.parametrize(
    "fields", [{"header_row": 0}, {"header_row": 1001}, {"file_id": "x"}, {"rows": 1}]
)
def test_invalid_requests_are_rejected(lab, fields):
    assert lab.register(**{"file_id": lab.upload(CSV), **fields}).status_code == 422


def test_failed_registration_saves_nothing(lab):
    unreadable = lab.upload(b'a,b\n1,"never closed\n')
    response = lab.register(unreadable)
    assert_error(response, 422, "file_unreadable")
    assert_error(lab.register(lab.upload(CSV), header_row=9), 422, "header_row_not_found")
    assert lab.client.get(lab.base).json() == {"datasets": [], "total": 0}


# Reading CSV


def test_values_are_read_as_written(lab):
    """A group called "None" is data, and 007 is not 7."""
    dataset = lab.inspect(b"id,group,na\n007,None,NA\n008,null,n/a\n009,Control,nan\n")
    _, group, na = dataset["inspection"]["columns"]
    assert (group["blank_count"], counts(group)) == (0, {"text": 3})
    assert (na["blank_count"], counts(na)) == (0, {"text": 3})
    rows = lab.preview(dataset["id"]).json()["rows"]
    assert rows[0] == {"row_number": 2, "values": ["007", "None", "NA"]}


def test_header_below_title_lines_with_other_delimiter(lab):
    content = b"My study, 2026\n\nid;height (cm)\nP1;12,5\nP2;13,1\n"
    dataset = lab.inspect(content, header_row=3)
    _, height = dataset["inspection"]["columns"]
    assert (height["name"], height["possible_unit"]) == ("height (cm)", "cm")
    assert dataset["row_count"] == 2
    # A decimal comma is flagged, not guessed at.
    assert counts(height) == {"text": 2}
    assert findings(dataset) == {("comma_numbers", 2): (2, 4)}


def test_table_findings(lab):
    content = b"id,,ID ,x\nP1,1,2,3\n\n \nP2,1,2\nP3,1,2,3,4\n\n\n"
    dataset = lab.inspect(content)
    assert dataset["row_count"] == 3
    assert [c["name"] for c in dataset["inspection"]["columns"]] == [
        "id", None, "ID ", "x", None
    ]
    assert findings(dataset) == {
        ("uneven_rows", None): (2, 5),
        ("blank_rows", None): (2, 3),  # trailing blank lines are ignored
        ("repeated_column_name", 1): (None, None),
        ("blank_column_name", 2): (None, None),
        ("repeated_column_name", 3): (None, None),
        ("blank_column_name", 5): (None, None),
    }


def test_trailing_empty_columns_are_ignored(lab):
    dataset = lab.inspect(b"id,x,,\nP1,1,,\n")
    assert dataset["column_count"] == 2
    assert findings(dataset) == {}


def test_header_only_table(lab):
    dataset = lab.inspect(b"id,x\n")
    assert dataset["row_count"] == 0
    assert findings(dataset) == {("no_data_rows", None): (None, None)}
    assert lab.preview(dataset["id"]).json() == {
        "columns": ["id", "x"], "rows": [], "has_shortened_text": False
    }


@pytest.mark.parametrize(
    "dates, expected",
    [
        (["03/04/2026", "05/04/2026"], {("ambiguous_dates", 1): (2, 2)}),
        (["03/04/2026", "25/04/2026"], {}),  # the second settles the order
        (["2026-04-03", "2026-04-25"], {}),
        (["04/04/2026"], {}),  # same either way
        (
            ["25/04/2026", "04/25/2026", "03/04/2026", "26/04/2026"],
            {("ambiguous_dates", 1): (1, 4), ("mixed_date_order", 1): (1, 3)},
        ),
    ],
)
def test_date_order_findings(lab, dates, expected):
    dataset = lab.inspect("\n".join(["date", *dates]).encode())
    [column] = dataset["inspection"]["columns"]
    assert counts(column) == {"date": len(dates)}
    assert findings(dataset) == expected


def test_overlong_column_names_suggest_a_wrong_header_row(lab):
    response = lab.register(lab.upload(b"x" * 256 + b",b\n1,2\n"))
    assert_error(response, 422, "invalid_column_name")


def test_size_limits(make_lab):
    lab = make_lab(max_dataset_cells=6)
    assert lab.register(lab.upload(b"a,b\n1,2\n3,4\n5,6\n")).status_code == 201
    too_long = lab.upload(b"a,b\n1,2\n3,4\n5,6\n7,8\n")
    assert_error(lab.register(too_long), 422, "dataset_too_large")


@pytest.mark.parametrize("wide_part", ["header", "row"])
def test_column_limit(lab, wide_part):
    wide = ",".join("1" * 1001)
    content = f"{wide}\n1\n" if wide_part == "header" else f"a\n{wide}\n"
    assert_error(lab.register(lab.upload(content.encode())), 422, "dataset_too_large")


# Reading Excel


def test_excel_types_and_preview(lab):
    content = make_xlsx(
        Data=[
            ["id", 2026, "when", "ok", "clock"],
            ["P1", 12.5, dt.datetime(2026, 3, 4), True, dt.time(9, 30)],
            [None, None, None, None, None],
            ["P2", None, dt.datetime(2026, 3, 5, 8), False, None],
        ]
    )
    dataset = lab.inspect(content, "data.xlsx")
    assert dataset["sheet_name"] == "Data"
    assert dataset["row_count"] == 2
    columns = dataset["inspection"]["columns"]
    assert [c["name"] for c in columns] == ["id", "2026", "when", "ok", "clock"]
    assert [counts(c) for c in columns] == [
        {"text": 2}, {"number": 1}, {"date": 2}, {"boolean": 2}, {"time": 1}
    ]
    assert [c["blank_count"] for c in columns] == [0, 1, 0, 0, 1]
    assert findings(dataset) == {("blank_rows", None): (1, 3)}

    preview = lab.preview(dataset["id"]).json()
    assert preview["columns"] == ["id", "2026", "when", "ok", "clock"]
    assert preview["rows"] == [
        {"row_number": 2, "values": ["P1", 12.5, "2026-03-04T00:00:00", True, "09:30:00"]},
        {"row_number": 4, "values": ["P2", None, "2026-03-05T08:00:00", False, None]},
    ]


def test_sheet_choice(lab):
    file_id = lab.upload(make_xlsx(First=[["a"], [1]], Second=[["b"], [2]]), "d.xlsx")
    response = lab.register(file_id)
    assert_error(response, 422, "sheet_required")
    assert "First, Second" in response.json()["detail"]["message"]
    assert_error(lab.register(file_id, sheet_name="Third"), 422, "sheet_not_found")

    dataset = lab.register(file_id, sheet_name="Second").json()
    assert dataset["sheet_name"] == "Second"
    assert dataset["inspection"]["columns"][0]["name"] == "b"
    assert lab.preview(dataset["id"]).json()["rows"][0]["values"] == [2]


def test_csv_has_no_sheets(lab):
    response = lab.register(lab.upload(CSV), sheet_name="Sheet1")
    assert_error(response, 422, "sheet_not_found")


def test_formulas_without_saved_results_are_flagged_not_blank(lab):
    # openpyxl writes formulas without results, as some export tools do.
    content = make_xlsx(Data=[["a", "double"], [1, "=A2*2"], [2, None], [3, "=A4*2"]])
    dataset = lab.inspect(content, "data.xlsx")
    double = dataset["inspection"]["columns"][1]
    assert (double["blank_count"], counts(double)) == (1, {})
    assert findings(dataset) == {("formula_without_result", 2): (2, 2)}
    assert lab.preview(dataset["id"]).json()["rows"][0]["values"] == [1, None]


def test_saved_formula_results_are_used(lab):
    content = make_xlsx(Data=[["a", "double"], [1, "=A2*2"]])
    with_result = io.BytesIO()
    with (
        zipfile.ZipFile(io.BytesIO(content)) as source,
        zipfile.ZipFile(with_result, "w") as target,
    ):
        for name in source.namelist():
            data = source.read(name)
            if name.startswith("xl/worksheets/"):
                assert b"<v></v>" in data or b"<v />" in data or b"<v/>" in data
                for empty in (b"<v></v>", b"<v />", b"<v/>"):
                    data = data.replace(empty, b"<v>2</v>")
            target.writestr(name, data)
    dataset = lab.inspect(with_result.getvalue(), "data.xlsx")
    assert counts(dataset["inspection"]["columns"][1]) == {"number": 1}
    assert findings(dataset) == {}


def test_formula_tag_is_found_across_chunks(monkeypatch):
    monkeypatch.setattr("app.dataset.reading._CHUNK", 3)
    assert _has_formulas(io.BytesIO(make_xlsx(A=[["=1+1"]])))
    assert not _has_formulas(io.BytesIO(make_xlsx(A=[["font", 1]])))


# Recognising values


@pytest.mark.parametrize(
    "text, kind",
    [
        ("12", Kind.NUMBER), ("-0.5", Kind.NUMBER), (" 7 ", Kind.NUMBER),
        (".5", Kind.NUMBER), ("5.", Kind.NUMBER), ("1.5e-3", Kind.NUMBER),
        ("20260304", Kind.NUMBER), ("nan", Kind.TEXT), ("inf", Kind.TEXT),
        ("1_000", Kind.TEXT), ("٣", Kind.TEXT), ("12 cm", Kind.TEXT), (".", Kind.TEXT),
        ("true", Kind.TEXT), ("9" * 41, Kind.TEXT), ("2026-03-04", Kind.DATE),
        ("2026/3/4", Kind.DATE), ("2026-03-04T10:30:00Z", Kind.DATE),
        ("4-Mar-26", Kind.DATE), ("04 March 2026", Kind.DATE),
        ("25.12.2026", Kind.DATE), ("2026-02-30", Kind.TEXT),
        ("31/31/2026", Kind.TEXT), ("4-Foo-2026", Kind.TEXT), ("0000-01-01", Kind.TEXT),
        ("9:30", Kind.TIME), ("09:30:15 PM", Kind.TIME), ("P1", Kind.TEXT),
    ],
)  # fmt: skip
def test_classify_text(text, kind):
    assert classify(text)[0] is kind


@pytest.mark.parametrize(
    "text, clue",
    [
        ("25/12/2026", Clue.DAY_FIRST), ("12/25/26", Clue.MONTH_FIRST),
        ("03/04/2026", Clue.UNCLEAR_ORDER), ("12,5", Clue.COMMA_NUMBER),
        ("1,234.5", Clue.COMMA_NUMBER), ("a,b", None), (",", None),
    ],
)  # fmt: skip
def test_clues(text, clue):
    assert classify(text)[1] is clue


# Preview


def test_preview_limits(lab):
    content = "n,t\n" + "".join(f"{i},{'x' * 501}\n" for i in range(150))
    dataset = lab.inspect(content.encode())
    default = lab.preview(dataset["id"]).json()
    assert len(default["rows"]) == 20
    assert default["has_shortened_text"] is True
    assert len(default["rows"][0]["values"][1]) == 500
    assert len(lab.preview(dataset["id"], rows=100).json()["rows"]) == 100
    assert lab.preview(dataset["id"], rows=101).status_code == 422
    assert lab.preview(dataset["id"], rows=0).status_code == 422


def test_preview_pads_short_rows(lab):
    dataset = lab.inspect(b"a,b,c\n1\n1,2,3\n")
    rows = lab.preview(dataset["id"]).json()["rows"]
    assert [r["values"] for r in rows] == [["1", None, None], ["1", "2", "3"]]


def test_original_files_are_untouched(lab):
    content = make_xlsx(Data=[["a"], [1]])
    dataset = lab.inspect(content, "data.xlsx")
    lab.preview(dataset["id"])
    [stored] = lab.env.stored_files()
    assert stored.read_bytes() == content


# Isolation and privacy


def test_references_must_belong_to_the_project(lab):
    other = uuid.uuid4()
    with lab.env.app.state.session_factory() as session:
        session.add(Project(id=other, name="Other"))
        session.flush()
        session.add(ProjectMember(project_id=other, user_id="alice"))
        session.commit()
    mine = lab.upload(CSV)
    foreign_file = lab.upload(CSV, project=other)
    foreign_experiment = lab.experiment(other)
    sibling_experiment = lab.experiment()
    dataset = lab.register(mine).json()

    assert_error(lab.register(foreign_file), 422, "file_not_found")
    assert_error(lab.register(str(uuid.uuid4())), 422, "file_not_found")
    response = lab.register(mine, experiment_id=foreign_experiment)
    assert_error(response, 422, "experiment_not_found")
    response = lab.register(
        mine, experiment_id=sibling_experiment, replaces_dataset_id=dataset["id"]
    )
    assert_error(response, 422, "replaced_dataset_not_found")

    elsewhere = f"/api/projects/{other}/datasets"
    for path in (f"{elsewhere}/{dataset['id']}", f"{elsewhere}/{dataset['id']}/preview"):
        assert_error(lab.client.get(path), 404, "dataset_not_found")
    assert lab.client.get(elsewhere).json()["total"] == 0
    assert lab.client.get(lab.base).json()["total"] == 1


def test_every_route_enforces_project_access(lab):
    file_id = lab.upload(CSV)
    url = f"{lab.base}/{lab.register(file_id).json()['id']}"
    body = {"experiment_id": lab.experiment_id, "file_id": file_id}
    for method, path, payload in [
        ("POST", lab.base, body),
        ("GET", lab.base, None),
        ("GET", url, None),
        ("GET", f"{url}/preview", None),
    ]:
        for user, status in (("mallory", 403), ("", 401)):
            response = lab.client.request(
                method, path, json=payload, headers={"X-User-Id": user}
            )
            assert response.status_code == status, (method, path)
    assert lab.client.get(lab.base).json()["total"] == 1


def test_values_are_neither_stored_nor_logged(lab, caplog):
    caplog.set_level(logging.DEBUG, logger="app")
    dataset = lab.inspect(b"secretcolumn\nsecretvalue\n")
    lab.register(lab.upload(b'secretcolumn\n"secretvalue\n'))
    assert "secretvalue" not in str(dataset)
    assert "Dataset registered" in caplog.text
    assert "Reading failed" in caplog.text
    assert "secret" not in caplog.text
