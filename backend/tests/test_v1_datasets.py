"""Datasets and their versions, as the frontend asks for them."""

import datetime as dt
import hashlib
import io
import threading
import uuid
import zipfile

import pytest
from conftest import CSV
from test_datasets import make_xlsx
from test_v1_documents import BOB, TIME, Brain

from app.database.models import (
    Dataset,
    DatasetVersion,
    Job,
    NamedDataset,
    ProjectFile,
)
from app.dataset.names import detect_unit, display_names
from app.ingestion.storage import LocalOriginalStorage

YIELD = (
    b"plot,grain_yield_t_ha,sampled_on,note\r\n"
    b"P1,4.10,2026-05-01,\r\n"
    b"P2,NA,2026-05-02,wet\r\n"
    b"P1,4.10,2026-05-01,\r\n"
    b"007, 5 ,2026-05-03,3\r\n"
)


class Data(Brain):
    """The datasets of one project, with one experiment."""

    def __init__(self, env):
        super().__init__(env)
        self.experiment_id = self.experiment()["id"]
        self.path = f"{self.project}/datasets"

    def register(
        self, name="Yield", content=YIELD, filename="yield.csv", status=201, **data
    ):
        fields = {"name": name, "experimentId": self.experiment_id, **data}
        fields = {key: value for key, value in fields.items() if value is not None}
        files = {"file": (filename, content)}
        return self.call("POST", self.path, status, files=files, data=fields)

    def add_version(self, dataset, content=CSV, filename="new.csv", status=201):
        path = f"{self.path}/{dataset['datasetId']}/versions"
        return self.call("POST", path, status, files={"file": (filename, content)})

    def versions(self):
        return self.call("GET", self.path)

    def of(self, ref, path="", status=200, **options):
        url = f"{self.path}/{ref['datasetId']}/versions/{ref['version']}{path}"
        return self.call("GET", url, status, **options)

    def read(self, content=YIELD, filename="yield.csv", **options):
        """Upload, process and open a new dataset."""
        ref = self.register(content=content, filename=filename, **options)
        self.work()
        return self.of(ref)

    def rows(self, ref, status=200, **params):
        return self.of(ref, "/rows", status, params=params)

    def original(self, ref):
        url = f"{self.path}/{ref['datasetId']}/versions/{ref['version']}/original"
        return self.env.client.get(f"/api/v1{url}")


@pytest.fixture
def data(env):
    return Data(env)


def failure(data, content, filename="data.csv"):
    """Why a stored file could not be read."""
    overview = data.read(content, filename)
    assert overview["dataset"]["status"] == "failed"
    assert overview["inspection"] is None
    assert data.count(Dataset) == 0
    return overview["inspectionError"]


# Registering


def test_a_new_dataset_is_stored_and_then_read(data):
    ref = data.register("  Grain yield ", description=" Two seasons ")
    assert ref == {"datasetId": ref["datasetId"], "name": "Grain yield", "version": 1}
    [listed] = data.versions()
    assert TIME.fullmatch(listed.pop("uploadedAt"))
    expected = ref | {
        "filename": "yield.csv", "format": "csv", "sizeBytes": len(YIELD),
        "status": "processing", "experimentId": data.experiment_id,
        "experimentName": "Field trial", "isLatest": True,
    }  # fmt: skip
    assert listed == expected
    assert ("dataset_registered", "Grain yield v1") in data.activity()

    data.work()
    overview = data.of(ref)
    assert overview["dataset"]["status"] == "processed"
    assert overview["description"] == "Two seasons"
    assert overview["projectId"] == str(data.env.project_id)
    assert (overview["versions"], overview["inspectionError"]) == ([1], None)


def test_the_overview_describes_the_table(data):
    inspection = data.read()["inspection"]
    columns = [tuple(column.values()) for column in inspection.pop("columns")]
    assert columns == [
        # name, type, missing, unique, unit
        ("plot", "mixed", 0, 3, None),
        ("grain_yield_t_ha", "number", 1, 2, "t/ha"),
        ("sampled_on", "date", 0, 3, None),
        ("note", "mixed", 2, 2, None),
    ]
    assert inspection == {
        "rowCount": 4,
        "missingValues": 3,
        "duplicateRows": 1,
        "preview": [
            ["P1", "4.10", "2026-05-01", None],
            ["P2", "NA", "2026-05-02", "wet"],
            ["P1", "4.10", "2026-05-01", None],
            ["007", " 5 ", "2026-05-03", "3"],
        ],
    }


def test_the_overview_is_complete_without_mappings_or_methodology(data):
    overview = data.read()
    assert overview["mappings"][0] == {
        "column": "plot", "variable": None, "status": "unmapped",
    }  # fmt: skip
    assert len(overview["mappings"]) == 4
    assert overview["methodologies"] == overview["variables"] == []
    assert overview["methodology"] is overview["unverifiedMethodology"] is None
    assert overview["researchSet"] is None
    assert [entry["description"] for entry in overview["log"]] == [
        "Created a working copy of yield.csv",
        "Read 4 rows and 4 columns",
        "Missing values were not filled in (3 found)",
        "Repeated rows were not removed (1 found)",
        "Units were not converted",
        "Unusual values were not corrected",
    ]
    assert [tuple(item.values()) for item in overview["readiness"]] == [
        ("inspection", True, "4 columns inspected"),
        ("mappings", False, "Needs verified methodology"),
        ("preparation", True, "Working copy created, no values changed"),
        ("methodology", False, "None applies to this experiment"),
        ("research_set", False, "Not prepared yet"),
    ]


def test_the_methodologies_that_apply_are_offered(data):
    older = data.verified(name="older.txt")
    elsewhere = data.experiment("Elsewhere")["id"]
    data.verified(name="elsewhere.txt", experimentId=elsewhere)
    newer = data.verified(name="newer.txt", experimentId=data.experiment_id)
    draft = data.processed(name="draft.txt")
    ref = data.register()
    data.work()

    overview = data.of(ref)
    offered = [item["filename"] for item in overview["methodologies"]]
    assert offered == ["newer.txt", "older.txt"]
    assert overview["methodology"]["documentId"] == newer["id"]
    assert overview["unverifiedMethodology"]["documentId"] == draft["id"]
    assert overview["variables"] == ["Plant height"]
    details = {item["step"]: item["detail"] for item in overview["readiness"]}
    assert details["methodology"] == "newer.txt v1"
    assert details["mappings"] == "0 columns confirmed"

    chosen = data.of(ref, params={"methodologyId": older["id"]})
    assert chosen["methodology"]["documentId"] == older["id"]
    for unknown in ("not-an-id", str(uuid.uuid4()), draft["id"]):
        shown = data.of(ref, params={"methodologyId": unknown})
        assert shown["methodology"]["documentId"] == newer["id"]


# Refused uploads


@pytest.mark.parametrize(
    "filename, content, message",
    [
        ("notes.txt", b"text", "This file type is not supported. Use CSV or XLSX."),
        ("plan.pdf", b"%PDF-1.4", "This file type is not supported. Use CSV or XLSX."),
        ("no_extension", b"a", "This file type is not supported. Use CSV or XLSX."),
        ("a.csv", b"", "The file is empty."),
        ("a.csv", b"x" * 1_100_000, "The file is larger than the 1 MB limit."),
    ],
)
def test_files_that_cannot_be_datasets_are_refused(make_env, filename, content, message):
    data = Data(make_env(max_file_size_bytes=1024 * 1024))
    error = data.register(content=content, filename=filename, status=422)
    assert error["message"] == message
    assert data.versions() == data.env.stored_files() == []


@pytest.mark.parametrize(
    "filename, content",
    [("a.xlsx", b"not a workbook"), ("a.xlsx", b"%PDF-1.4\n"), ("a.csv", b"a\0b")],
)
def test_content_that_does_not_match_the_name_is_refused(data, filename, content):
    data.register(content=content, filename=filename, status=422)
    assert data.versions() == data.env.stored_files() == []


@pytest.mark.parametrize(
    "fields, message",
    [
        ({"name": "  "}, "Enter a name."),
        ({"name": None}, "Enter a name."),
        ({"name": "YIELD"}, 'A dataset named "YIELD" already exists.'),
        ({"name": "Other", "experimentId": None}, "Choose an experiment."),
        ({"name": "Other", "experimentId": str(uuid.uuid4())}, "Choose an experiment."),
    ],
)
def test_incomplete_registrations_are_refused(data, fields, message):
    data.register("Yield")
    stored = data.env.stored_files()
    assert data.register(status=422, **fields)["message"] == message
    assert data.env.stored_files() == stored
    assert (data.count(NamedDataset), data.count(DatasetVersion)) == (1, 1)


def test_long_or_broken_text_is_refused(data):
    data.register("x" * 121, status=422)
    data.register("two\nlines", status=422)
    data.register("Fine", description="x" * 301, status=422)
    assert data.versions() == []


def test_an_experiment_of_another_project_is_refused(data, other_project):
    path = f"/projects/{other_project}/experiments"
    body = {"name": "Elsewhere", "description": ""}
    other = data.call("POST", path, 201, json=body)["id"]
    error = data.register(experimentId=other, status=422)
    assert error["message"] == "Choose an experiment."


@pytest.mark.parametrize("broken", ["storage", "record"])
def test_an_upload_that_fails_on_the_server_leaves_nothing(data, monkeypatch, broken):
    def fail(*_args, **_options):
        raise OSError("secret path")

    before = data.activity()
    if broken == "storage":
        monkeypatch.setattr(LocalOriginalStorage, "save", fail)
    else:
        monkeypatch.setattr("app.dataset.versions.record_activity", fail)
    error = data.register(status=503)
    assert error["code"] == "unavailable"
    assert "secret" not in error["message"]
    assert data.versions() == data.env.stored_files() == []
    for model in (NamedDataset, DatasetVersion, ProjectFile, Job):
        assert data.count(model) == 0
    assert data.activity() == before

    monkeypatch.undo()
    assert data.register()["version"] == 1  # the name is still free


# Files that cannot be read


def test_unreadable_files_are_kept_and_explained(data):
    ref = data.register(content=b'a,b\n1,"never closed\n', filename="broken.csv")
    data.work()
    overview = data.of(ref)
    assert overview["dataset"]["status"] == "failed"
    assert overview["inspectionError"]
    assert overview["mappings"] == overview["log"] == []
    assert not any(item["complete"] for item in overview["readiness"])
    assert data.rows(ref, 409)["message"] == overview["inspectionError"]
    assert data.original(ref).content == b'a,b\n1,"never closed\n'


@pytest.mark.parametrize("content", [b"\r\n , \r\n", b"plot,yield\r\n", b"a,b\n,\n"])
def test_a_file_without_a_table_is_explained(data, content):
    assert failure(data, content) == (
        "No table was found. The file needs a header row and at least one data row."
    )


def test_a_damaged_workbook_is_explained(data):
    damaged = io.BytesIO()
    with (
        zipfile.ZipFile(io.BytesIO(make_xlsx(Data=[["a"], [1]]))) as source,
        zipfile.ZipFile(damaged, "w") as target,
    ):
        for name in source.namelist():
            content = source.read(name)
            is_sheet = name.startswith("xl/worksheets/")
            target.writestr(name, content[: len(content) // 2] if is_sheet else content)
    message = failure(data, damaged.getvalue(), "a.xlsx")
    assert message == "The file could not be read. It may be damaged."


def test_a_sheet_is_never_guessed(data):
    several = make_xlsx(Yield=[["a"], [1]], Soil=[["b"], [2]], Empty=[])
    message = failure(data, several, "trial.xlsx")
    assert message.startswith("This workbook has data in more than one sheet: Yield, Soil.")


def test_a_table_that_is_too_large_is_explained(make_env):
    data = Data(make_env(max_dataset_cells=6))
    assert failure(data, YIELD) == "The table has more than 6 cells."


def test_an_unexpected_failure_is_shown_without_details(data, monkeypatch):
    def fail(*_):
        raise RuntimeError("secret")

    monkeypatch.setattr("app.ingestion.reader.locate_table", fail)
    message = failure(data, YIELD)
    assert message == "The file could not be read. It may be damaged."


def test_processing_twice_changes_nothing(data):
    before = data.read()
    state = data.env.app.state
    with data.sessions() as session:
        [version] = session.query(DatasetVersion)
        state.jobs.add(
            session, "process_dataset_version", {"version_id": str(version.id)}
        )
        session.commit()
    data.work()
    assert data.of(before["dataset"]) == before
    assert data.count(Dataset) == 1


# Versions


def test_versions_share_one_identity_and_keep_their_own_data(data):
    first = data.register()
    data.work()
    before = data.of(first)
    second = data.add_version(first, CSV, "completely different.csv")
    assert second == first | {"version": 2}
    data.work()

    after = data.of(first)
    assert after["inspection"] == before["inspection"]
    assert (after["dataset"]["isLatest"], after["versions"]) == (False, [2, 1])
    assert data.of(second)["inspection"]["rowCount"] == 2
    listed = [(v["version"], v["filename"], v["isLatest"]) for v in data.versions()]
    assert listed == [(2, "completely different.csv", True), (1, "yield.csv", False)]
    assert data.original(first).content == YIELD
    assert data.original(second).content == CSV
    assert data.count(NamedDataset) == 1
    assert ("dataset_registered", "Yield v2") in data.activity()

    with data.sessions() as session:  # mapping suggestions follow this link
        tables = {t.id: t.replaces_dataset_id for t in session.query(Dataset)}
        [newer] = [t for t in tables.values() if t]
        assert tables[newer] is None


def test_the_same_file_again_is_still_a_new_version(data):
    first = data.register()
    assert data.add_version(first, YIELD, "yield.csv")["version"] == 2
    assert len(data.env.stored_files()) == 2


def test_the_same_filename_does_not_join_two_datasets(data):
    first, second = data.register("One"), data.register("Two")
    assert first["datasetId"] != second["datasetId"]
    assert second["version"] == 1


def test_a_failed_version_keeps_its_number_and_the_others(data):
    first = data.register()
    broken = data.add_version(first, b"only a header\n")
    third = data.add_version(first)
    data.work()
    statuses = {v["version"]: v["status"] for v in data.versions()}
    assert statuses == {1: "processed", 2: "failed", 3: "processed"}
    assert (broken["version"], third["version"]) == (2, 3)


def test_versions_need_an_existing_dataset(data, other_project):
    ref = data.register()
    unknown = {"datasetId": uuid.uuid4()}
    error = data.add_version(unknown, status=404)
    assert error["message"] == "This dataset does not exist."
    url = f"/projects/{other_project}/datasets/{ref['datasetId']}/versions"
    data.call("POST", url, 404, files={"file": ("a.csv", CSV)})
    data.add_version(ref, b"", status=422)
    assert len(data.versions()) == len(data.env.stored_files()) == 1


def at_once(count, action):
    results = []
    barrier = threading.Barrier(count)

    def run():
        barrier.wait()
        results.append(action())

    threads = [threading.Thread(target=run) for _ in range(count)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    return results


def test_simultaneous_versions_get_different_numbers(data):
    ref = data.register()
    results = at_once(4, lambda: data.add_version(ref))
    assert sorted(r["version"] for r in results) == [2, 3, 4, 5]
    assert data.count(DatasetVersion) == data.count(Job) == 5
    assert len(data.env.stored_files()) == 5


def test_a_name_is_given_only_once_even_at_the_same_moment(data):
    url = f"/api/v1{data.path}"
    fields = {"name": "Yield", "experimentId": data.experiment_id}

    def register():
        files = {"file": ("a.csv", CSV)}
        return data.env.client.post(url, files=files, data=fields)

    results = at_once(4, register)
    assert sorted(r.status_code for r in results) == [201, 422, 422, 422]
    refused = {r.json()["message"] for r in results if r.status_code == 422}
    assert refused == {'A dataset named "Yield" already exists.'}
    assert data.count(NamedDataset) == len(data.env.stored_files()) == 1


# Rows


def test_rows_are_given_page_by_page_in_file_order(data):
    content = "n\n" + "".join(f"{n}\n" for n in range(1, 46))
    ref = data.read(content.encode())["dataset"]
    pages = [data.rows(ref, page=page, pageSize=20) for page in (1, 2, 3, 4)]
    assert [len(page["items"]) for page in pages] == [20, 20, 5, 0]
    assert {page["total"] for page in pages} == {45}
    items = [value for page in pages for [value] in page["items"]]
    assert items == [str(n) for n in range(1, 46)]
    assert data.rows(ref) == pages[0]
    assert len(data.of(ref)["inspection"]["preview"]) == 15


@pytest.mark.parametrize("params", [{"page": 0}, {"pageSize": 0}, {"pageSize": 101}])
def test_impossible_pages_are_refused(data, params):
    data.rows(data.read()["dataset"], 422, **params)


def test_rows_wait_until_the_file_was_read(data):
    ref = data.register()
    assert data.rows(ref, 409)["message"] == "This dataset is still being processed."
    overview = data.of(ref)
    assert overview["inspection"] is overview["inspectionError"] is None


def test_blank_and_short_rows(data):
    overview = data.read(b"\n\na,b\n1,2\n\n , \n3\n1,2\n\n")
    assert overview["inspection"]["rowCount"] == 3
    assert data.rows(overview["dataset"])["items"] == [["1", "2"], ["3", None], ["1", "2"]]
    log = [entry["description"] for entry in overview["log"]]
    assert "Skipped 2 rows without any values" in log


def test_columns_without_a_usable_name_get_one(data):
    overview = data.read(b"a,,a\n1,2,3\n")
    names = [column["name"] for column in overview["inspection"]["columns"]]
    assert names == ["a", "Column 2", "a (2)"]
    assert [mapping["column"] for mapping in overview["mappings"]] == names


def test_an_excel_dataset(data):
    content = make_xlsx(
        Empty=[],
        Data=[
            ["id", "height (cm)", "day", "ok", "total"],
            ["P1", 12.5, dt.datetime(2026, 5, 1), True, "=B2*2"],
            ["P2", 7, dt.datetime(2026, 5, 2, 8, 30), False, None],
        ],
    )
    overview = data.read(content, "trial.xlsx")
    assert overview["dataset"]["format"] == "xlsx"
    assert data.rows(overview["dataset"])["items"] == [
        ["P1", "12.5", "2026-05-01", "TRUE", None],
        ["P2", "7", "2026-05-02T08:30:00", "FALSE", None],
    ]
    columns = overview["inspection"]["columns"]
    assert [column["type"] for column in columns] == [
        "text", "number", "date", "text", "empty",
    ]  # fmt: skip
    assert columns[1]["unit"] == "cm"
    assert "1 formula without a saved result" in overview["log"][-1]["description"]


# Originals


@pytest.mark.parametrize(
    "filename, content",
    [
        ("Yield é 1.csv", b"\xef\xbb\xbfa;b\r\n1,5;x\r\n\r\n"),
        ("trial.xlsx", make_xlsx(Data=[["a"], [1]])),
    ],
)
def test_the_original_is_never_changed(data, filename, content):
    ref = data.register(content=content, filename=filename)
    data.work()
    data.of(ref)
    data.rows(ref)
    data.add_version(ref)
    data.work()

    response = data.original(ref)
    assert response.content == content
    assert response.headers["content-length"] == str(len(content))
    assert response.headers["content-type"] == "application/octet-stream"
    assert response.headers["x-content-type-options"] == "nosniff"
    disposition = response.headers["content-disposition"]
    assert disposition.startswith("attachment; filename*=UTF-8''")
    with data.sessions() as session:
        [file] = session.query(ProjectFile).filter_by(original_filename=filename)
        assert file.sha256 == hashlib.sha256(content).hexdigest()


def test_a_missing_original_is_reported(data):
    ref = data.read()["dataset"]
    for path in data.env.stored_files():
        path.chmod(0o600)
        path.unlink()
    response = data.original(ref)
    assert response.status_code == 404
    assert response.json()["message"] == "The original file could not be found."
    overview = data.of(ref)
    assert overview["inspection"] is None
    assert overview["inspectionError"]


# Access


@pytest.mark.parametrize("path", ["", "/rows", "/original"])
def test_only_what_exists_in_the_own_project_is_shown(data, other_project, path):
    ref = data.read()["dataset"]
    message = "This dataset version does not exist."
    assert data.of(ref | {"version": 2}, path, 404)["message"] == message
    assert data.of(ref | {"datasetId": uuid.uuid4()}, path, 404)["message"] == message
    url = f"/projects/{other_project}/datasets/{ref['datasetId']}/versions/1{path}"
    assert data.call("GET", url, 404)["message"] == message
    assert data.of(ref, path, 404, headers=BOB)["message"] == "This project does not exist."


def test_strangers_cannot_list_or_upload(data):
    data.call("GET", data.path, 404, headers=BOB)
    data.call("POST", data.path, 404, headers=BOB, files={"file": ("a.csv", CSV)})
    assert data.env.stored_files() == []


# Together with the older endpoints


def older(data, method, path, status, **options):
    url = f"/api/projects/{data.env.project_id}/{path}"
    response = data.env.client.request(method, url, **options)
    assert response.status_code == status, response.text
    return response.json()


def test_older_datasets_are_versions_too(data):
    def register(filename, replaces=None):
        file = data.env.upload((filename, YIELD, "text/csv")).json()["accepted"][0]
        body = {
            "experiment_id": data.experiment_id,
            "file_id": file["id"],
            "replaces_dataset_id": replaces and replaces["id"],
        }
        return older(data, "POST", "datasets", 201, json=body)

    first = register("yield.csv")
    register("yield_new.csv", replaces=first)
    other = register("YIELD.csv")
    listed = [(v["datasetId"], v["name"], v["version"]) for v in data.versions()]
    assert listed == [
        (other["id"], "YIELD (2)", 1),
        (first["id"], "yield", 2),
        (first["id"], "yield", 1),
    ]
    ref = {"datasetId": first["id"], "version": 2}
    assert data.of(ref)["inspection"]["rowCount"] == 4
    assert data.add_version(ref)["version"] == 3


def test_new_datasets_can_be_validated_with_the_older_endpoints(data):
    ref = data.register()
    data.work()
    [table] = older(data, "GET", "datasets", 200)["datasets"]
    # The frontend starts validation itself, so nothing has run yet.
    path = f"datasets/{table['id']}/validation-runs"
    assert older(data, "GET", path, 200)["runs"] == []
    assert older(data, "POST", path, 201)["status"] == "completed"
    overview = data.overview()
    assert overview["recentRuns"][0]["dataset"] == ref
    assert overview["statistics"]["datasets"] == 1


def test_the_dashboard_counts_named_datasets(data):
    ref = data.register("One")
    data.add_version(ref)
    data.register("Two", b"only a header\n")
    data.work()
    overview = data.overview()
    assert overview["statistics"]["datasets"] == 2  # a failed one was registered too
    assert overview["experiments"][0]["datasetCount"] == 2
    uploads = [(u["name"], u["version"]) for u in overview["recentUploads"]]
    assert uploads == [("Two", 1), ("One", 2), ("One", 1)]


# Names


def test_every_column_gets_its_own_name():
    names = ["a", " a ", None, "", "Column 3", "a (2)"]
    assert display_names(names) == [
        "a", "a (2)", "Column 3", "Column 4", "Column 3 (2)", "a (2) (2)",
    ]  # fmt: skip


@pytest.mark.parametrize(
    "name, unit",
    [
        ("Height (cm)", "cm"),
        ("Height [mm]", "mm"),
        ("grain_yield_t_ha", "t/ha"),
        ("n_rate_kg_ha", "kg/ha"),
        ("nitrate_n_mg_kg", "mg/kg"),
        ("relative_humidity_pct", "%"),
        ("Moisture %", "%"),
        ("Yield (first cut)", None),
        ("weight", None),
        ("mg", None),
        ("running", None),
    ],
)
def test_units_are_read_from_names(name, unit):
    assert detect_unit(name) == unit
