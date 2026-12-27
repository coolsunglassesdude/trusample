import logging
import uuid
from concurrent.futures import ThreadPoolExecutor
from types import SimpleNamespace

import pytest

from app.database.models import ColumnRole
from app.dataset.inspection import ColumnProfile, split_unit
from app.dataset.matching import Basis, Variable, same_unit, suggest
from app.dataset.values import Kind

CSV = b"Plant ID,Treatment,Date,Plant height (cm),Notes\nP1,Control,2026-03-04,12.5,ok\n"
VARIABLES = [{"name": "Plant height", "unit": "cm"}]
# Confirms every column of CSV.
FULL = [
    {"position": 1, "role": "sample_id"},
    {"position": 2, "role": "group"},
    {"position": 3, "role": "timestamp"},
    {"position": 4, "role": "variable", "variable": "Plant height", "unit": "cm"},
    {"position": 5, "role": "ignored"},
]


@pytest.fixture
def lab(env):
    client = env.client
    base = f"/api/projects/{env.project_id}"
    experiment_id = client.post(f"{base}/experiments", json={"name": "S"}).json()["id"]
    methodology = f"{base}/experiments/{experiment_id}/methodology"

    def activate(variables=VARIABLES, **others):
        """Activate a new version containing exactly these requirements."""
        draft = client.post(f"{methodology}/versions").json()
        url = f"{methodology}/versions/{draft['version']}"
        for old in draft["requirements"]:
            client.delete(f"{url}/requirements/{old['id']}")
        items = [("variable", v) for v in variables] + list(others.items())
        for kind, value in items:
            body = {"kind": kind, "value": value}
            assert client.post(f"{url}/requirements", json=body).status_code == 201
        assert client.post(f"{url}/activate").status_code == 200
        return draft["version"]

    def register(content=CSV, **fields):
        upload = env.upload(("plants.csv", content, "text/csv")).json()
        file_id = upload["accepted"][0]["id"]
        body = {"experiment_id": experiment_id, "file_id": file_id, **fields}
        return client.post(f"{base}/datasets", json=body).json()["id"]

    def save(dataset_id, columns, version=1):
        return client.put(
            f"{base}/datasets/{dataset_id}/mapping",
            json={"methodology_version": version, "columns": columns},
        )

    return SimpleNamespace(
        env=env,
        client=client,
        base=base,
        activate=activate,
        register=register,
        save=save,
        get=lambda id: client.get(f"{base}/datasets/{id}/mapping").json(),
    )


def assert_error(response, status, code):
    assert response.status_code == status, response.text
    assert response.json()["detail"]["code"] == code


def issues(mapping):
    return {(i["code"], i["variable"] or i["column_position"]) for i in mapping["issues"]}


def suggestions(mapping):
    return {
        c["position"]: (
            c["suggestion"]["role"], c["suggestion"]["variable"], c["suggestion"]["unit"],
            c["suggestion"]["basis"],
        )
        for c in mapping["columns"]
        if c["suggestion"]
    }


def confirmed(mapping):
    return {
        c["position"]: (
            c["confirmed"]["role"], c["confirmed"]["variable"], c["confirmed"]["unit"]
        )
        for c in mapping["columns"]
        if c["confirmed"]
    }


# Reading and confirming


def test_suggestions_do_not_count_until_confirmed(lab):
    lab.activate(sample_size={"count": 30}, group={"name": "Control"},
                 duration={"amount": 6, "unit": "week"})
    dataset_id = lab.register()
    mapping = lab.get(dataset_id)

    assert mapping["dataset_id"] == dataset_id
    assert mapping["methodology_version"] == 1
    assert mapping["variables"] == [
        {"name": "Plant height", "unit": "cm", "required": True}
    ]
    assert suggestions(mapping) == {
        1: ("sample_id", None, None, "typical_column"),
        2: ("group", None, None, "typical_column"),
        3: ("timestamp", None, None, "typical_column"),
        4: ("variable", "Plant height", "cm", "same_name"),
    }
    assert [c["suggestion"] and c["suggestion"]["uncertain"] for c in mapping["columns"]] == [
        True, True, True, False, None
    ]
    assert confirmed(mapping) == {}
    assert issues(mapping) == {
        ("required_variable_unmapped", "Plant height"),
        ("sample_id_unmapped", None),
        ("group_unmapped", None),
        ("timestamp_unmapped", None),
    }


def test_confirming_everything_resolves_all_issues(lab):
    lab.activate(sample_size={"count": 30}, group={"name": "Control"},
                 measurement_interval={"every": 1, "unit": "day"})
    dataset_id = lab.register()
    response = lab.save(dataset_id, FULL)

    assert response.status_code == 200
    mapping = response.json()
    assert mapping["issues"] == []
    assert suggestions(mapping) == {}
    assert confirmed(mapping) == {
        1: ("sample_id", None, None),
        2: ("group", None, None),
        3: ("timestamp", None, None),
        4: ("variable", "Plant height", "cm"),
        5: ("ignored", None, None),
    }
    details = mapping["columns"][3]["confirmed"]
    assert details["confirmed_by"] == "alice"
    assert details["confirmed_at"].endswith("Z")
    assert details["methodology_version"] == 1
    assert details["needs_confirmation"] is False
    assert lab.get(dataset_id) == mapping


def test_saving_replaces_earlier_decisions(lab):
    lab.activate()
    dataset_id = lab.register()
    lab.save(dataset_id, FULL)
    mapping = lab.save(dataset_id, [FULL[0]]).json()
    assert confirmed(mapping) == {1: ("sample_id", None, None)}
    assert suggestions(mapping)[4][1] == "Plant height"  # undecided again
    assert confirmed(lab.save(dataset_id, []).json()) == {}


def test_only_needed_roles_are_reported_missing(lab):
    lab.activate(variables=[{"name": "Height", "required": False}])
    assert lab.get(lab.register())["issues"] == []


def test_a_group_column_can_also_hold_a_variable(lab):
    lab.activate(variables=[{"name": "treatment"}])
    dataset_id = lab.register()
    assert suggestions(lab.get(dataset_id))[2] == (
        "group", "treatment", None, "typical_column"
    )
    column = {"position": 2, "role": "group", "variable": "TREATMENT"}
    mapping = lab.save(dataset_id, [column]).json()
    # Stored with the methodology's own spelling.
    assert confirmed(mapping) == {2: ("group", "treatment", None)}
    assert mapping["issues"] == []


@pytest.mark.parametrize(
    "unit, expected",
    [("mm", "unit_different"), (None, "unit_unknown"), ("CM", "unit_different")],
)
def test_unit_differences_are_reported_not_converted(lab, unit, expected):
    lab.activate()
    column = {**FULL[3], "unit": unit}
    mapping = lab.save(lab.register(), [column]).json()
    assert issues(mapping) == {(expected, "Plant height")}
    assert confirmed(mapping)[4][2] == unit


@pytest.mark.parametrize(
    "columns, code",
    [
        ([{"position": 6, "role": "ignored"}], "column_not_found"),
        ([{"position": 1, "role": "variable"}], "variable_required"),
        ([{"position": 1, "role": "sample_id", "unit": "cm"}], "variable_required"),
        (
            [{"position": 1, "role": "ignored", "variable": "Plant height"}],
            "variable_not_allowed",
        ),
        (
            [{"position": 1, "role": "variable", "variable": "Width"}],
            "variable_not_in_methodology",
        ),
        ([FULL[0], {"position": 1, "role": "group"}], "repeated_column"),
        ([FULL[3], {**FULL[3], "position": 5}], "repeated_variable"),
        ([FULL[0], {"position": 2, "role": "sample_id"}], "repeated_role"),
    ],
)
def test_invalid_decisions_change_nothing(lab, columns, code):
    lab.activate()
    dataset_id = lab.register()
    before = lab.save(dataset_id, FULL).json()
    assert_error(lab.save(dataset_id, columns), 422, code)
    assert lab.get(dataset_id) == before


@pytest.mark.parametrize(
    "column",
    [{"position": 0, "role": "ignored"}, {"position": 1, "role": "date"},
     {"position": 1}, {"position": 1, "role": "ignored", "status": "confirmed"},
     {"position": 1, "role": "variable", "variable": " "}],
)
def test_malformed_requests_are_rejected(lab, column):
    lab.activate()
    assert lab.save(lab.register(), [column]).status_code == 422


# Changes over time


def test_without_an_active_methodology(lab):
    dataset_id = lab.register()
    mapping = lab.get(dataset_id)
    assert (mapping["methodology_version"], mapping["variables"]) == (None, [])
    assert issues(mapping) == {("no_active_methodology", None)}
    assert set(suggestions(mapping)) == {1, 2, 3}
    assert_error(lab.save(dataset_id, []), 409, "no_active_methodology")


def test_saving_against_a_replaced_methodology_is_refused(lab):
    lab.activate()
    dataset_id = lab.register()
    lab.activate()
    assert_error(lab.save(dataset_id, FULL, version=1), 409, "methodology_changed")
    assert confirmed(lab.get(dataset_id)) == {}
    assert lab.save(dataset_id, FULL, version=2).status_code == 200


def test_unrelated_methodology_changes_keep_decisions(lab):
    lab.activate()
    dataset_id = lab.register()
    lab.save(dataset_id, FULL)
    lab.activate(variables=[{"name": "PLANT HEIGHT", "unit": "cm"}, {"name": "Light"}])
    mapping = lab.get(dataset_id)
    assert not any(c["confirmed"]["needs_confirmation"] for c in mapping["columns"])
    assert issues(mapping) == {("required_variable_unmapped", "Light")}


@pytest.mark.parametrize(
    "variables, expected",
    [
        ([{"name": "Light"}], {
            ("variable_removed", "Plant height"),
            ("required_variable_unmapped", "Light"),
        }),
        ([{"name": "Plant height", "unit": "mm"}], {
            ("expected_unit_changed", "Plant height"),
            ("required_variable_unmapped", "Plant height"),
        }),
    ],
)
def test_outdated_decisions_must_be_confirmed_again(lab, variables, expected):
    lab.activate()
    dataset_id = lab.register()
    lab.save(dataset_id, FULL)
    lab.activate(variables=variables)

    mapping = lab.get(dataset_id)
    flags = [c["confirmed"]["needs_confirmation"] for c in mapping["columns"]]
    assert flags == [False, False, False, True, False]
    assert issues(mapping) == expected


def test_revised_dataset_offers_earlier_decisions_for_confirmation(lab):
    lab.activate(variables=[*VARIABLES, {"name": "Notes"}])
    first = lab.register()
    lab.save(first, [
        {"position": 1, "role": "ignored"},
        FULL[3],
        {"position": 5, "role": "variable", "variable": "Notes"},
    ])
    # Columns moved; the height column now has another unit in its name.
    revised = b"Notes,Plant ID,Plant height (mm)\nok,P1,125\n"
    second = lab.register(revised, replaces_dataset_id=first)

    mapping = lab.get(second)
    assert confirmed(mapping) == {}
    assert suggestions(mapping) == {
        1: ("variable", "Notes", None, "previous_dataset"),
        2: ("ignored", None, None, "previous_dataset"),
        3: ("variable", "Plant height", "mm", "same_name"),
    }
    assert len(confirmed(lab.get(first))) == 3  # the earlier dataset is unchanged


def test_earlier_decisions_are_not_offered_for_removed_variables(lab):
    lab.activate()
    first = lab.register()
    lab.save(first, [FULL[3]])
    lab.activate(variables=[{"name": "Light"}])
    second = lab.register(replaces_dataset_id=first)
    assert 4 not in suggestions(lab.get(second))


def test_simultaneous_saves_leave_one_complete_mapping(lab):
    lab.activate()
    dataset_id = lab.register()
    choices = [FULL[:2], FULL[2:], [{"position": 5, "role": "sample_id"}], FULL]
    with ThreadPoolExecutor(4) as pool:
        saves = list(pool.map(lambda c: lab.save(dataset_id, c), choices))
    assert all(r.status_code in (200, 409) for r in saves)
    final = set(confirmed(lab.get(dataset_id)))
    assert final in [{c["position"] for c in choice} for choice in choices]


# Matching


def columns(*names, dates=()):
    return [
        ColumnProfile(
            position=n,
            name=name,
            possible_unit=split_unit(name)[1],
            blank_count=0,
            value_counts={k: int(k is (Kind.DATE if n in dates else Kind.TEXT)) for k in Kind},
        )
        for n, name in enumerate(names, start=1)
    ]


def match(names, variables):
    variables = [Variable(*v, True) if isinstance(v, tuple) else Variable(v, None, True)
                 for v in variables]
    return {
        position: (s.variable, s.unit, s.basis.value)
        for position, s in suggest(columns(*names), variables, ()).items()
        if s.variable
    }


@pytest.mark.parametrize(
    "column, variable, unit",
    [
        ("PLANT_HEIGHT", "Plant height", None),
        ("PlantHeight", "Plant height", None),
        ("  plant-height ", "Plant height", None),
        ("Plant height [cm]", ("Plant height", "cm"), "cm"),
        ("plant_height_cm", ("Plant height", "cm"), "cm"),
        ("Plant height (mm)", ("Plant height", "cm"), "mm"),
        ("Soil_pH", "soil pH", None),
        ("Größe", "GRÖSSE", None),
        ("conc_µM", ("Conc", "μM"), "μM"),  # two forms of the micro sign
    ],
)
def test_same_names_match(column, variable, unit):
    name = variable[0] if isinstance(variable, tuple) else variable
    assert match([column], [variable]) == {1: (name, unit, "same_name")}


@pytest.mark.parametrize(
    "names, variables, expected",
    [
        (["Height"], ["Plant height"], {1: ("Plant height", None, "similar_name")}),
        (["Plant hieght"], ["Plant height"], {1: ("Plant height", None, "similar_name")}),
        (["Height"], ["Plant height", "Leaf height"], {}),  # no way to choose
        (["Height", "height"], ["Height"], {}),
        (["Height", "Plant height"], ["Plant height"], {
            2: ("Plant height", None, "same_name")
        }),
        (["Height 1", "Height 2"], ["Height 2"], {2: ("Height 2", None, "same_name")}),
        (["Height 1"], ["Height 2"], {}),
        (["Width", None, "%"], ["Height"], {}),
        (["conc_MM"], [("Conc", "mM")], {1: ("Conc", None, "similar_name")}),
    ],
)
def test_similar_and_unclear_names(names, variables, expected):
    assert match(names, variables) == expected


def test_role_suggestions():
    def roles(*names, taken=(), dates=()):
        found = suggest(columns(*names, dates=dates), [], taken)
        assert all(s.basis is Basis.TYPICAL_COLUMN and s.uncertain for s in found.values())
        return {position: s.role.value for position, s in found.items()}

    assert roles("sample_id", "group", "Harvested", dates=[3]) == {
        1: "sample_id", 2: "group", 3: "timestamp"
    }
    assert roles("plant id", "site id") == {}  # either could be the sample
    assert roles("sample_id", taken=[ColumnRole.SAMPLE_ID]) == {}
    assert roles("identity", "grouping", "Height") == {}


def test_units_are_compared_as_written():
    assert same_unit(" cm", "cm") and same_unit(None, None) and same_unit("µm", "μm")
    assert not same_unit("mM", "MM") and not same_unit("cm", None)


# Isolation and privacy


def test_mapping_is_isolated_and_enforces_access(lab, other_project):
    lab.activate()
    dataset_id = lab.register()
    before = lab.save(dataset_id, FULL).json()
    body = {"methodology_version": 1, "columns": []}
    own = f"{lab.base}/datasets/{dataset_id}/mapping"
    foreign = f"/api/projects/{other_project}/datasets/{dataset_id}/mapping"
    unknown = f"{lab.base}/datasets/{uuid.uuid4()}/mapping"

    for method, payload in (("GET", None), ("PUT", body)):
        for path in (foreign, unknown):
            response = lab.client.request(method, path, json=payload)
            assert_error(response, 404, "dataset_not_found")
        for user, status in (("mallory", 403), ("", 401)):
            response = lab.client.request(
                method, own, json=payload, headers={"X-User-Id": user}
            )
            assert response.status_code == status
    assert lab.get(dataset_id) == before


def test_logs_do_not_reveal_names(lab, caplog):
    caplog.set_level(logging.DEBUG, logger="app")
    lab.activate(variables=[{"name": "secretvariable"}])
    dataset_id = lab.register(b"secretvariable\n1\n")
    lab.save(dataset_id, [{"position": 1, "role": "variable", "variable": "secretvariable"}])
    assert "Mapping saved" in caplog.text
    assert "secret" not in caplog.text
