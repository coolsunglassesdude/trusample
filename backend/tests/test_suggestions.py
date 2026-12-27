"""Candidate methodology requirements found in documents."""

import hashlib

import pytest
from conftest import CSV
from test_documents import PDF_MIME, lines, make_pdf
from test_methodology import assert_error, lab  # noqa: F401  (fixture)

from app.database.models import DocumentPassage
from app.project_brain.candidates import find_candidates

PLAN = (
    b"Methods\n"
    b"A total of 30 tomato plants were grown for six weeks.\n"
    b"Plant height (cm) was measured every 24 hours.\n"
)


def passage(text, section=None, page=1):
    return DocumentPassage(text=text, section=section, page=page, line=None)


def find(text, section=None):
    """(kind, value without empty fields) for every candidate in the text."""
    search = find_candidates([passage(text, section)])
    return [
        (c.kind.value, {k: v for k, v in c.value.items() if v is not None})
        for c in search.candidates
    ]


def interval(every, unit, variable=None, **more):
    value = {"every": every, "unit": unit, **more}
    return "measurement_interval", value | ({"variable": variable} if variable else {})


def variable(name, unit=None):
    value = {"name": name, "required": True}
    return "variable", value | ({"unit": unit} if unit else {})


def expected(name, **value):
    return "expected_range", {"variable": name, **value}


# What the rules find


@pytest.mark.parametrize(
    "text, count, group",
    [
        ("A total of thirty tomato plants were grown indoors.", 30, None),
        (
            "The participants were 20 Polish students, nine of whom were women.",
            20,
            None,
        ),
        ("We recruited 1,250 adult patients.", 1250, None),
        ("Twenty-four mice were randomly divided into cages.", 24, None),
        ("Sample size: 40", 40, None),
        ("The sample size will be 40.", 40, None),
        ("The control group (n = 15) received water.", 15, "control"),
    ],
)
def test_sample_size(text, count, group):
    value = {"count": count} | ({"group": group} if group else {})
    assert ("sample_size", value) in find(text)


@pytest.mark.parametrize(
    "text",
    [
        "There were 15 plants used per group.",
        "Two plants died and were not included.",
        "In total, 4 patients were excluded or withdrew after they were enrolled.",
        "Previous studies used 50 plants.",
        "Lee et al. (2014) used 50 plants.",
        "Plant 7 was moved.",
    ],
)
def test_other_counts_are_not_the_sample_size(text):
    assert "sample_size" not in dict(find(text))


@pytest.mark.parametrize(
    "text, found",
    [
        (
            "Plant height (cm), leaf area and soil pH were measured every 24 hours"
            " ± 1 hour.",
            [
                variable("Plant height", "cm"),
                variable("leaf area"),
                variable("soil pH"),
                *(
                    interval(24, "hour", name, tolerance=1)
                    for name in ("Plant height", "leaf area", "soil pH")
                ),
            ],
        ),
        (
            "Leaf colour was recorded weekly.",
            [variable("Leaf colour"), interval(1, "week", "Leaf colour")],
        ),
        ("Stem diameter was measured in mm.", [variable("Stem diameter", "mm")]),
        (
            "We measured heart rate every other day.",
            [variable("heart rate"), interval(2, "day", "heart rate")],
        ),
        ("Measurements were taken once a month.", [interval(1, "month")]),
        # A line break in the middle of a sentence.
        (
            "Plant height was measured every\n24 hours.",
            [variable("Plant height"), interval(24, "hour", "Plant height")],
        ),
        # Not measurements, or not a fixed interval.
        ("Plants were watered daily.", []),
        ("Height was measured and plants were watered daily.", [variable("Height")]),
        ("Height was measured twice daily.", [variable("Height")]),
        ("Height was not measured.", []),
    ],
)
def test_variables_and_intervals(text, found):
    assert find(text) == found


@pytest.mark.parametrize(
    "text, amount, unit",
    [
        ("The plants were grown for six weeks.", 6, "week"),
        ("The trial will last 12 weeks.", 12, "week"),
        ("A 10-day experiment was planned.", 10, "day"),
        ("Study duration: 3 months", 3, "month"),
    ],
)
def test_duration(text, amount, unit):
    assert find(text) == [("duration", {"amount": amount, "unit": unit})]


@pytest.mark.parametrize(
    "text",
    ["Samples were heated for 10 min.", "Staff had worked there for 6 years."],
)
def test_other_times_are_not_the_duration(text):
    assert "duration" not in dict(find(text))


def test_groups():
    text = "Plants were divided into two groups: control, low light and high light."
    names = [value["name"] for kind, value in find(text) if kind == "group"]
    assert names == ["control", "low light", "high light"]
    assert find("The placebo group received sugar.") == [("group", {"name": "placebo"})]
    assert find("Each group and age group was asked.") == []


@pytest.mark.parametrize(
    "text, found",
    [
        (
            "Soil pH was maintained between 6.0 and 6.8.",
            expected("Soil pH", min=6.0, max=6.8),
        ),
        (
            "Air temperature was kept at 21.5 ± 0.2 °C.",
            expected("Air temperature", min=21.3, max=21.7, unit="°C"),
        ),
        ("Humidity must not exceed 70 %.", expected("Humidity", max=70, unit="%")),
        ("Scores must be at least 0.", expected("Scores", min=0)),
        (
            "The acceptable range for storage temperature is -80 to -60 °C.",
            expected("storage temperature", min=-80, max=-60, unit="°C"),
        ),
    ],
)
def test_expected_ranges(text, found):
    assert find(text) == [found]


def test_observed_ranges_are_not_expected_ranges():
    assert find("Height ranged from 3 to 9 cm.") == []


# Where they were found


def test_page_section_and_quote_point_to_the_source():
    passages = [
        passage("Methods\nPlants were potted. Leaf area was\n", "2. Methods", 3),
        passage("recorded every 2 days. They grew.\n", "2. Methods", 4),
    ]
    found = find_candidates(passages).candidates
    assert [(c.kind.value, c.page) for c in found] == [
        ("variable", 3),
        ("measurement_interval", 4),
    ]
    assert {c.section for c in found} == {"2. Methods"}
    assert {c.quote for c in found} == {"Leaf area was recorded every 2 days."}


@pytest.mark.parametrize(
    "text, section",
    [
        ("Limits\n", "Limits"),
        ("Methods\nLimits\n", "Limits"),  # a heading right under another one
        ("  2.  Limits of \nthe  values \n", "2. Limits of the values"),
    ],
)
def test_a_heading_is_not_part_of_the_sentence_below_it(text, section):
    text += "Leaf area must be between 5\nand 60 cm²."
    [candidate] = find_candidates([passage(text, section)]).candidates
    assert candidate.value["variable"] == "Leaf area"
    assert candidate.quote == "Leaf area must be between 5 and 60 cm²."


def test_sections_about_other_work_or_results_are_skipped_and_reported():
    text = "A total of 50 plants were used."
    sections = [
        "1. Introduction",
        "1.1. Light",
        "2. Methods",
        "3. Results",
        "3.1 Growth",
        "4. Appendix",
        "References",
    ]
    search = find_candidates([passage(text, section) for section in sections])
    assert [c.section for c in search.candidates] == ["2. Methods"]
    assert search.skipped_sections == [
        "1. Introduction",
        "1.1. Light",
        "3. Results",
        "3.1 Growth",
        "References",
    ]


def test_text_without_full_stops_is_searched_completely():
    text = "word " * 1000 + "Sample size: 40 " + "word " * 1000
    [candidate] = find_candidates([passage(text)]).candidates
    assert candidate.value["count"] == 40
    assert len(candidate.quote) <= 1000


# Adding them to a draft


def suggest(lab, file_id, version=1):  # noqa: F811
    return lab.client.post(
        f"{lab.base}/versions/{version}/suggestions", json={"source_file_id": file_id}
    )


def test_suggestions_wait_for_the_researcher(lab):  # noqa: F811
    lab.draft()
    manual = lab.add("duration", {"amount": 6, "unit": "week"}).json()
    file_id = lab.upload(name="plan.txt", content=PLAN)

    response = suggest(lab, file_id)
    assert response.status_code == 201
    body = response.json()
    assert [r["kind"] for r in body["added"]] == [
        "sample_size",
        "variable",
        "measurement_interval",
    ]
    assert body["already_present"] == 1  # the duration, entered by hand
    assert body["skipped_sections"] == []
    first = body["added"][0]
    assert first["origin"] == "extracted"
    assert (first["review_status"], first["reviewed_by"]) == ("suggested", None)
    assert first["source_file"]["id"] == file_id
    assert first["source_section"] == "Methods"
    assert first["source_quote"] == (
        "A total of 30 tomato plants were grown for six weeks."
    )

    # Nothing becomes authoritative by itself.
    assert_error(lab.activate(), 409, "unreviewed_requirements")
    assert lab.get(1)["requirements"][0] == manual

    for requirement in body["added"]:
        decision = "rejected" if requirement is first else "verified"
        url = f"{lab.requirement(requirement['id'])}/review"
        assert lab.client.post(url, json={"decision": decision}).status_code == 200
    assert lab.activate().status_code == 200
    active = lab.client.get(lab.base).json()["requirements"]
    assert [r["kind"] for r in active] == [
        "duration",
        "variable",
        "measurement_interval",
    ]
    # The quote stays with the requirement in later versions.
    copied = lab.draft().json()["requirements"]
    assert copied[1]["source_quote"] == "Plant height (cm) was measured every 24 hours."


def test_searching_again_adds_nothing_even_after_a_rejection(lab):  # noqa: F811
    lab.draft()
    file_id = lab.upload(name="plan.txt", content=PLAN)
    added = suggest(lab, file_id).json()["added"]
    lab.client.post(
        f"{lab.requirement(added[0]['id'])}/review", json={"decision": "rejected"}
    )
    before = lab.get(1)

    again = suggest(lab, file_id).json()
    assert (again["added"], again["already_present"]) == ([], len(added))
    assert lab.get(1) == before


def test_conflicting_suggestions_are_left_to_the_researcher(lab):  # noqa: F811
    lab.draft()
    text = b"Sample size: 30.\n\nThe sample size will be 40.\n"
    added = suggest(lab, lab.upload(content=text)).json()["added"]
    assert [r["value"]["count"] for r in added] == [30, 40]
    for requirement in added:
        url = f"{lab.requirement(requirement['id'])}/review"
        lab.client.post(url, json={"decision": "verified"})
    assert_error(lab.activate(), 409, "conflicting_requirements")


def test_editing_a_suggestion_keeps_its_quote_until_the_file_changes(lab):  # noqa: F811
    lab.draft()
    added = suggest(lab, lab.upload(name="plan.txt", content=PLAN)).json()["added"]
    url = lab.requirement(added[0]["id"])

    edited = lab.client.patch(url, json={"value": {"count": 31}}).json()
    assert edited["source_quote"] == added[0]["source_quote"]
    assert lab.client.patch(url, json={"source_quote": "x"}).status_code == 422
    moved = lab.client.patch(url, json={"source_file_id": lab.upload()}).json()
    assert moved["source_quote"] is None


def test_pdf_suggestions_have_the_pdf_page_and_original_is_unchanged(lab):  # noqa: F811
    lab.draft()
    data = make_pdf(
        lines("Methods", "Plants were potted."),
        lines("Leaf area was recorded weekly."),
    )
    response = lab.env.upload(("plan.pdf", data, PDF_MIME))
    record = response.json()["accepted"][0]
    added = suggest(lab, record["id"]).json()["added"]
    assert {r["source_page"] for r in added} == {2}
    [stored] = lab.env.stored_files()
    assert hashlib.sha256(stored.read_bytes()).hexdigest() == record["sha256"]


def test_suggestion_errors_change_nothing(lab):  # noqa: F811
    plan = lab.upload(content=PLAN)
    assert_error(suggest(lab, plan), 404, "methodology_version_not_found")
    lab.draft()

    other = lab.add_project()
    foreign = lab.upload(project_id=other, content=PLAN)
    assert_error(suggest(lab, foreign), 422, "source_file_not_found")
    table = lab.env.upload(("a.csv", CSV, "text/csv")).json()["accepted"][0]["id"]
    assert_error(suggest(lab, table), 422, "no_extracted_text")
    assert lab.get(1)["requirements"] == []

    lab.add()
    lab.activate()
    assert_error(suggest(lab, plan), 409, "version_not_editable")
    url = f"{lab.base}/versions/1/suggestions"
    response = lab.client.post(
        url, json={"source_file_id": plan}, headers={"X-User-Id": "mallory"}
    )
    assert response.status_code == 403


def test_no_document_text_in_logs(lab, caplog):  # noqa: F811
    lab.draft()
    caplog.set_level("DEBUG", logger="app")
    suggest(lab, lab.upload(content=PLAN))
    assert "Suggested requirements" in caplog.text
    assert "tomato" not in caplog.text
