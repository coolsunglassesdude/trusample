"""Linking the columns of a dataset version to the variables of a methodology."""

import uuid

import pytest
from test_datasets import make_xlsx
from test_v1_datasets import Data, at_once
from test_v1_documents import BOB, TIME

from app.database.models import ColumnMapping, DatasetMapping, PreparationEntry
from app.dataset.names import detect_unit, to_words
from app.dataset.variable_mapping import link_columns

TRIAL = b"plot,grain_yield_t_ha,height_max_cm,note\nP1,4.1,80,x\nP2,3.9,82,y\n"
VARIABLES = "Plot, grain yield and plant height"
SUGGESTED = [
    ("plot", "Plot", "suggested"),
    ("grain_yield_t_ha", "Grain yield", "suggested"),
    ("height_max_cm", "Plant height", "needs_review"),
    ("note", None, "unmapped"),
]


class Lab(Data):
    """One processed dataset version, and methodology with chosen variables."""

    def methodology(
        self, variables=VARIABLES, name="plan.txt", content=b"Plants are green.", **data
    ):
        document = self.processed(name, content, **data)
        kind = "required_variables" if variables else "sample_size"
        self.add(document, kind, variables or "24 plants")
        return self.on(document, "POST", "/verify")["id"]

    def dataset(self, content=TRIAL, **options):
        return self.read(content, **options)["dataset"]

    def change(self, ref, path, body, status=200, method="POST", **options):
        url = f"{self.path}/{ref['datasetId']}/versions/{ref['version']}{path}"
        return self.call(method, url, status, json=body, **options)

    def set(self, ref, column, variable, status=200, methodology=None, **options):
        body = {"methodologyId": methodology, "column": column, "variable": variable}
        return self.change(ref, "/mappings", body, status, "PUT", **options)

    def confirm(self, ref, status=200, methodology=None):
        body = {"methodologyId": methodology}
        return self.change(ref, "/mappings/confirm-suggested", body, status)


@pytest.fixture
def lab(env):
    return Lab(env)


def links(overview):
    return [tuple(mapping.values()) for mapping in overview["mappings"]]


def steps(overview):
    return {item["step"]: (item["complete"], item["detail"]) for item in overview["readiness"]}


def decided(overview):
    return [e["description"] for e in overview["log"] if e["kind"] == "researcher"]


# Suggestions


def test_suggestions_count_for_nothing_until_confirmed(lab):
    lab.methodology()
    overview = lab.of(lab.dataset())
    assert overview["variables"] == ["Plot", "Grain yield", "Plant height"]
    assert links(overview) == SUGGESTED
    assert steps(overview)["mappings"] == (False, "3 columns waiting for you")
    assert lab.count(DatasetMapping) == lab.count(PreparationEntry) == 0


@pytest.mark.parametrize(
    "columns, variables, expected",
    [
        # Equally good answers are never chosen between.
        (["yield_kg_ha", "yield_t_ha"], ["Yield"], ["Yield?", "Yield?"]),
        (["Yield", "Yield (2)"], ["Yield"], ["Yield?", "Yield?"]),
        (["height_start", "height_end"], ["Plant height"], ["Plant height?"] * 2),
        (["height_cm"], ["Plant height", "Root height"], [None]),
        (["yield"], ["Yield (t/ha)", "Yield (kg/ha)"], [None]),
        # The best answer is taken, wherever it is.
        (["plant_id", "plant_height_max"], ["Plant height"], [None, "Plant height?"]),
        (["height_cm", "height"], ["Plant height", "Height"], ["Height?", "Height?"]),
        (
            ["height_cm", "root_height"],
            ["Plant height", "Root height"],
            ["Plant height?", "Root height"],
        ),
        # Names that only share something meaningless have nothing in common.
        (["date_of_birth", "rate_of_growth"], ["Number of plants"], [None, None]),
        (["depth_30"], ["Nitrate at 30"], [None]),
        (["%", "___", "Column 3"], ["Moisture %"], [None, None, None]),
        (["GRAIN YIELD (t/ha)"], ["Grain yield"], ["Grain yield"]),
        (["a"], [], [None]),
    ],
)
def test_what_is_suggested(columns, variables, expected):
    """A question mark stands for "needs review"."""
    found = link_columns(columns, variables, {})
    assert [link.column for link in found] == columns
    marks = {"suggested": "", "needs_review": "?"}
    assert [
        link.variable and link.variable + marks[link.status] for link in found
    ] == expected
    assert {link.status for link in found if not link.variable} <= {"unmapped"}


def test_decisions_settle_what_was_unclear():
    columns = ["yield_kg_ha", "yield_t_ha"]
    found = link_columns(columns, ["Yield"], {"yield_t_ha": "Yield"})
    assert [(link.variable, link.status) for link in found] == [
        (None, "unmapped"),
        ("Yield", "confirmed"),
    ]
    found = link_columns(columns, ["Yield"], {"yield_t_ha": None})
    assert [(link.variable, link.status) for link in found] == [
        ("Yield", "suggested"),
        (None, "unmapped"),
    ]


@pytest.mark.parametrize(
    "name, words",
    [
        ("grain_yield_t_ha", ("grain", "yield")),
        ("Height (cm)", ("height",)),
        ("Yield (first cut)", ("yield", "first", "cut")),
        ("Größe_mm", ("größe",)),
        ("mg", ("mg",)),
        ("%", ("%",)),
        ("___", ()),
    ],
)
def test_words_leave_out_the_unit(name, words):
    assert to_words(name) == words
    assert detect_unit("Größe_mm") == "mm"


# Deciding


def test_a_decision_is_saved_and_logged(lab):
    lab.methodology()
    ref = lab.dataset()
    saved = lab.set(ref, "height_max_cm", "Plant height")
    assert links(saved)[2] == ("height_max_cm", "Plant height", "confirmed")
    assert links(saved)[:2] == SUGGESTED[:2]
    entry = saved["log"][-1]
    assert TIME.fullmatch(entry["occurredAt"])
    assert (entry["kind"], entry["description"]) == (
        "researcher",
        "Confirmed that height_max_cm is Plant height",
    )
    assert [e["kind"] for e in saved["log"]].index("researcher") == len(saved["log"]) - 1
    assert lab.of(ref) == saved

    with lab.sessions() as session:
        [mapping] = session.query(DatasetMapping)
        assert (mapping.column_position, mapping.decided_by) == (3, "alice")


def test_any_column_can_hold_any_variable(lab):
    lab.methodology()
    ref = lab.dataset()
    saved = lab.set(ref, "note", "Grain yield")
    assert links(saved)[3] == ("note", "Grain yield", "confirmed")
    assert links(saved)[1] == ("grain_yield_t_ha", None, "unmapped")


def test_decisions_can_be_changed_and_the_log_keeps_them_all(lab):
    lab.methodology()
    ref = lab.dataset()
    lab.set(ref, "plot", "Grain yield")
    lab.set(ref, "plot", "Plot")
    left = lab.set(ref, "plot", None)
    assert links(left)[0] == ("plot", None, "unmapped")  # and not suggested again
    assert decided(left) == [
        "Confirmed that plot is Grain yield",
        "Confirmed that plot is Plot",
        "Left plot unmapped",
    ]
    assert lab.count(DatasetMapping) == 1


def test_repeating_a_decision_changes_nothing(lab):
    lab.methodology()
    ref = lab.dataset()
    first = lab.set(ref, "plot", "Plot")
    assert lab.set(ref, "plot", "Plot") == first
    left = lab.set(ref, "note", None)
    assert lab.set(ref, "note", None) == left
    assert len(decided(left)) == 2


def test_only_exact_matches_are_confirmed_together(lab):
    lab.methodology()
    ref = lab.dataset()
    saved = lab.confirm(ref)
    assert [status for *_, status in links(saved)] == [
        "confirmed", "confirmed", "needs_review", "unmapped",
    ]  # fmt: skip
    assert decided(saved) == [
        "Confirmed that plot is Plot",
        "Confirmed that grain_yield_t_ha is Grain yield",
    ]
    assert steps(saved)["mappings"] == (False, "1 column waiting for you")
    error = lab.confirm(ref, 422)
    assert error["message"] == "There are no suggested mappings to confirm."

    done = lab.set(ref, "height_max_cm", "Plant height")
    assert steps(done)["mappings"] == (True, "3 columns confirmed")


def test_equal_matches_are_not_confirmed_together(lab):
    lab.methodology("Yield")
    ref = lab.dataset(b"yield_kg_ha,yield_t_ha\n1,2\n")
    lab.confirm(ref, 422)
    saved = lab.set(ref, "yield_t_ha", "Yield")
    assert links(saved) == [
        ("yield_kg_ha", None, "unmapped"),
        ("yield_t_ha", "Yield", "confirmed"),
    ]


def test_dismissing_everything_is_not_ready(lab):
    lab.methodology("Plot")
    ref = lab.dataset()
    saved = lab.set(ref, "plot", None)
    assert steps(saved)["mappings"] == (False, "0 columns confirmed")


def test_columns_with_unusual_names_can_be_mapped(lab):
    lab.methodology("Yield")
    ref = lab.dataset(
        make_xlsx(Data=[["a/b?c=1&d", "two\nlines", None], [1, 2, 3]]),
        filename="odd.xlsx",
    )
    for column in ("a/b?c=1&d", "two\nlines", "Column 3"):
        saved = lab.set(ref, column, "Yield")
        assert (column, "Yield", "confirmed") in links(saved)
        lab.set(ref, column, None)


# Refusals


@pytest.mark.parametrize(
    "column, variable, message",
    [
        ("unknown", "Plot", "This column cannot be mapped."),
        ("", None, "This column cannot be mapped."),
        ("PLOT", "Plot", "This column cannot be mapped."),
        ("note", "Colour", "The methodology does not name this variable."),
        ("note", "plot", "The methodology does not name this variable."),
        ("note", "Plot", "Plot is already mapped to plot."),
    ],
)
def test_impossible_decisions_change_nothing(lab, column, variable, message):
    lab.methodology()
    ref = lab.dataset()
    before = lab.set(ref, "plot", "Plot")
    assert lab.set(ref, column, variable, 422) == {"code": "invalid", "message": message}
    assert lab.of(ref) == before


@pytest.mark.parametrize(
    "body",
    [
        {},
        {"column": "plot", "variable": "Plot"},
        {"methodologyId": None, "column": "plot"},
        {"methodologyId": None, "column": 1, "variable": None},
        {"methodologyId": "x", "column": "plot", "variable": None},
        {"methodologyId": None, "column": "plot", "variable": None, "status": "confirmed"},
    ],
)
def test_malformed_requests_are_refused(lab, body):
    lab.methodology()
    ref = lab.dataset()
    assert lab.change(ref, "/mappings", body, 422, "PUT")["code"] == "invalid"
    assert lab.count(DatasetMapping) == 0


def test_nothing_can_be_mapped_without_verified_methodology(lab):
    draft = lab.processed()["id"]
    ref = lab.dataset()
    assert lab.set(ref, "plot", None, 422)["message"] == "This column cannot be mapped."
    message = "There are no suggested mappings to confirm."
    assert lab.confirm(ref, 422)["message"] == message
    message = "This methodology does not apply to this dataset."
    assert lab.set(ref, "plot", None, 422, draft)["message"] == message


def test_another_methodology_is_never_used_instead(lab, other_project):
    lab.methodology()
    elsewhere = lab.experiment("Elsewhere")["id"]
    other = lab.methodology(name="other.txt", experimentId=elsewhere)
    ref = lab.dataset()
    for methodology in (other, str(uuid.uuid4())):
        for error in (
            lab.set(ref, "plot", "Plot", 422, methodology),
            lab.confirm(ref, 422, methodology),
        ):
            assert error["message"] == "This methodology does not apply to this dataset."
    assert lab.count(DatasetMapping) == 0


def test_a_file_must_have_been_read(lab):
    lab.methodology()
    ref = lab.register(content=b"only a header\n")
    message = "This dataset is still being processed."
    assert lab.set(ref, "plot", None, 409)["message"] == message
    assert lab.confirm(ref, 409)["message"] == message
    lab.work()
    assert lab.set(ref, "plot", None, 409)["message"].startswith("No table was found.")


# Methodologies and versions


def test_each_methodology_has_its_own_decisions(lab):
    first = lab.methodology("Plot", "first.txt")
    second = lab.methodology("Grain yield", "second.txt")
    ref = lab.dataset()
    lab.set(ref, "plot", "Plot", methodology=first)
    saved = lab.set(ref, "grain_yield_t_ha", "Grain yield", methodology=second)
    assert links(saved)[:2] == [
        ("plot", None, "unmapped"),
        ("grain_yield_t_ha", "Grain yield", "confirmed"),
    ]
    shown = lab.of(ref, params={"methodologyId": first})
    assert links(shown)[0] == ("plot", "Plot", "confirmed")
    assert len(decided(shown)) == 2  # one log for the version


def test_the_best_methodology_is_preselected(lab):
    def chosen(ref):
        return lab.of(ref)["methodology"]["documentId"]

    best = lab.methodology("Plot and grain yield", "best.txt")
    older = lab.methodology("Plot", "older.txt")
    newer = lab.methodology("Plot", "newer.txt")
    ref = lab.dataset()
    assert chosen(ref) == best
    lab.set(ref, "plot", "Plot", methodology=older)
    assert chosen(ref) == older  # the one used last
    lab.set(ref, "note", None, methodology=newer)
    assert chosen(ref) == newer
    again = lab.add_version(ref, b"other\n1\n")
    lab.work()
    assert chosen(again) == newer  # all match equally badly, so the newest


def test_methodology_without_variables_has_nothing_to_map(lab):
    lab.methodology(None)
    overview = lab.of(lab.dataset())
    assert overview["variables"] == []
    assert {status for *_, status in links(overview)} == {"unmapped"}


def test_a_new_version_starts_without_decisions(lab):
    lab.methodology()
    ref = lab.dataset()
    before = lab.confirm(ref)
    second = lab.add_version(ref, TRIAL)
    lab.work()
    overview = lab.of(second)
    assert links(overview) == SUGGESTED
    assert decided(overview) == []
    lab.set(second, "plot", None)
    after = lab.of(ref)
    assert (links(after), after["log"]) == (links(before), before["log"])


def test_deleting_methodology_removes_its_decisions_only(lab):
    first = lab.methodology("Plot", "first.txt")
    second = lab.methodology("Grain yield", "second.txt")
    ref = lab.dataset()
    lab.set(ref, "plot", "Plot", methodology=first)
    lab.set(ref, "grain_yield_t_ha", "Grain yield", methodology=second)
    lab.on({"id": second}, "DELETE", status=204)
    overview = lab.of(ref)
    assert overview["methodology"]["documentId"] == first
    assert links(overview)[0] == ("plot", "Plot", "confirmed")
    assert len(decided(overview)) == 2  # what was done stays on record
    assert lab.count(DatasetMapping) == 1


def test_mapping_never_touches_the_data(lab):
    lab.methodology()
    ref = lab.dataset()
    before, rows = lab.of(ref), lab.rows(ref)
    lab.confirm(ref)
    after = lab.of(ref)
    assert after["inspection"] == before["inspection"]
    assert lab.rows(ref) == rows
    assert lab.original(ref).content == TRIAL
    assert lab.count(ColumnMapping) == 0  # those belong to the older endpoints


# At the same time, and by others


def test_simultaneous_decisions_give_a_variable_one_column(lab):
    lab.methodology("Colour")
    ref = lab.dataset()
    columns = ["plot", "grain_yield_t_ha", "height_max_cm", "note"]
    url = f"/api/v1{lab.path}/{ref['datasetId']}/versions/1/mappings"
    queue = list(columns)

    def decide():
        body = {"methodologyId": None, "column": queue.pop(), "variable": "Colour"}
        return lab.env.client.put(url, json=body).status_code

    assert sorted(at_once(4, decide)) == [200, 422, 422, 422]
    assert lab.count(DatasetMapping) == lab.count(PreparationEntry) == 1


def test_confirming_twice_at_once_saves_each_decision_once(lab):
    lab.methodology()
    ref = lab.dataset()
    url = f"/api/v1{lab.path}/{ref['datasetId']}/versions/1/mappings/confirm-suggested"
    results = at_once(
        3, lambda: lab.env.client.post(url, json={"methodologyId": None}).status_code
    )
    assert sorted(results) == [200, 422, 422]
    assert len(decided(lab.of(ref))) == 2


@pytest.mark.parametrize(
    "method, path",
    [
        ("PUT", "/mappings"),
        ("POST", "/mappings/confirm-suggested"),
        ("POST", "/research-set"),
    ],
)
def test_only_versions_in_the_own_project_can_be_prepared(
    lab, other_project, method, path
):
    lab.methodology()
    ref = lab.dataset()
    body = {"methodologyId": None}
    if method == "PUT":
        body |= {"column": "plot", "variable": "Plot"}
    error = lab.change(ref, path, body, 404, method, headers=BOB)
    assert error["message"] == "This project does not exist."
    error = lab.change(ref | {"version": 2}, path, body, 404, method)
    assert error["message"] == "This dataset version does not exist."
    url = f"/projects/{other_project}/datasets/{ref['datasetId']}/versions/1{path}"
    lab.call(method, url, 404, json=body)
    assert lab.count(PreparationEntry) == 0


def test_logs_do_not_reveal_names(lab, caplog):
    caplog.set_level("DEBUG", "app")
    lab.methodology()
    ref = lab.dataset()
    lab.confirm(ref)
    lab.change(ref, "/research-set", {"methodologyId": None})
    for secret in ("grain", "Plot", "plan.txt"):
        assert secret not in caplog.text
