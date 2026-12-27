"""The rules of Methodology-Based Validation."""

import pytest
from test_general_checks import load

from app.checks.general import SUGGESTION
from app.checks.methodology import check_requirement
from app.checks.variables import CheckedData, Requirement, key_of
from app.checks.wording import describe_name, in_text, listing, plural, singular
from app.database.models import RequirementType
from app.documents.statements import interpret


def data(content, mappings, *statements):
    """``mappings`` are column to variable, as a researcher confirmed them."""
    table = load(content)
    columns = {column.name: column for column in table.columns}
    return CheckedData(
        table,
        {variable: columns[name] for name, variable in mappings.items()},
        tuple(requirement(kind, text) for kind, text in statements),
    )


def requirement(kind, text):
    kind = RequirementType(kind)
    return Requirement(kind, text, interpret(kind, text))


def check(kind, text, content, mappings, *others):
    """Severity, title and row numbers in the file."""
    context = data(content, mappings, (kind, text), *others)
    found = check_requirement(requirement(kind, text), context)
    for finding in found:
        assert finding.description
        assert all(isinstance(value, str) for value in finding.evidence.values())
        assert finding.severity.value == "information" or (
            SUGGESTION in finding.evidence or "Not checked" in finding.evidence
        )
    return [
        (f.severity.value, f.title, [context.table.numbers[i] for i in f.rows])
        for f in found
    ]


def reason(kind, text, content, mappings, *others):
    """Why a requirement was not checked."""
    context = data(content, mappings, (kind, text), *others)
    [found] = check_requirement(requirement(kind, text), context)
    assert (found.severity.value, list(found.rows)) == ("needs_review", [])
    assert found.title.endswith("could not be checked")
    assert found.evidence["Reason"] in found.description
    return found.evidence["Reason"]


def lines(header, rows):
    return "\n".join([header, *(",".join(map(str, row)) for row in rows)])


# Sample size


PLANTS = lines(
    "plant_id,treatment,h",
    [("P1", "a", 1), ("P1", "a", 2), ("P2", "b", 1), ("p2", "b", 2)],
)
PLANT = {"plant_id": "Plant", "treatment": "Treatment"}


def test_units_are_counted_and_not_rows():
    assert check("sample_size", "2 plants", PLANTS, PLANT) == [
        ("information", "2 unique plants found, as required", [])
    ]
    assert check("sample_size", "4 plants", PLANTS, PLANT) == [
        ("error", "Only 2 of 4 required plant values found", [])
    ]


def test_more_than_stated_is_a_warning_unless_it_is_a_minimum():
    assert check("sample_size", "1 plant", PLANTS, PLANT) == [
        ("warning", "2 unique plants found, 1 more than stated", [])
    ]
    assert check("sample_size", "At least 1 plant", PLANTS, PLANT) == [
        ("information", "2 unique plants found, as required", [])
    ]


def test_sample_size_for_each_group():
    text = "One plant per treatment"
    assert check("sample_size", text, PLANTS, PLANT) == [
        ("information", "1 unique plant found for each treatment, as required", [])
    ]
    more = PLANTS + "\nP3,b,1"
    assert check("sample_size", "Two plants per treatment", more, PLANT) == [
        ("error", "Treatment a has fewer than 2 plants", [])
    ]
    assert check("sample_size", text, more, PLANT) == [
        ("warning", "Treatment b has more than 1 plant", [])
    ]


def test_a_month_can_be_a_survey():
    rows = [
        (s, f"2026-0{m}") for m in (3, 4) for s in ("S1", "S2") if (s, m) != ("S2", 4)
    ]
    table = lines("station,survey_month", rows)
    mappings = {"station": "Station", "survey_month": "Survey month"}
    assert check(
        "sample_size", "Two fixed stations on every survey", table, mappings
    ) == [("error", "Survey month 2026-04 has fewer than 2 stations", [])]


def test_rows_without_an_id_leave_a_doubt():
    [(severity, title, _)] = check("sample_size", "2 plants", PLANTS + "\n,b,3", PLANT)
    assert severity == "needs_review"
    assert (
        title
        == "2 unique plants found, as required, but not every row could be checked"
    )


def test_what_was_counted_must_be_clear():
    assert "what was counted" in reason("sample_size", "n = 24", PLANTS, PLANT)
    assert reason("sample_size", "24 leaves", PLANTS, PLANT) == (
        'No column is confirmed as "leaves".'
    )
    assert "one thing" in reason("sample_size", "20-24 plants", PLANTS, PLANT)


def test_a_part_of_the_units_is_not_taken_for_all_of_them():
    table = PLANTS.replace(",a,", ",control,")
    assert "only some of the rows" in reason(
        "sample_size", "2 control plants", table, PLANT
    )
    [(severity, _, _)] = check("sample_size", "2 wheat plants", table, PLANT)
    assert severity == "information"


def test_a_column_that_was_not_confirmed_is_never_used():
    assert reason("sample_size", "2 plants", PLANTS, {"treatment": "Treatment"})
    assert reason("sample_size", "2 plants", PLANTS, {})


# Required variables


def test_every_variable_needs_a_confirmed_column_with_values():
    text = "Plant, treatment and height"
    assert check("required_variables", text, PLANTS, PLANT) == [
        ("error", "No column is mapped to Height", [])
    ]
    assert check("required_variables", text, PLANTS, PLANT | {"h": "Height"}) == [
        ("information", "All 3 required variables have a column", [])
    ]
    empty = lines("plant_id,h", [("P1", ""), ("P2", "NA")])
    mappings = {"plant_id": "Plant", "h": "Height"}
    assert check("required_variables", "Plant and height", empty, mappings) == [
        ("error", "No values were recorded for Height", [2, 3])
    ]


# Groups and conditions


RATES = lines("plot,rate_kg_ha", [("P1", 0), ("P2", "60.0"), ("P3", 120), ("P4", 60)])
RATE = {"plot": "Plot", "rate_kg_ha": "Rate"}


def test_levels_are_compared_as_numbers():
    text = "Rates of 0, 60 and 120 kg/ha"
    assert check("groups_conditions", text, RATES, RATE) == [
        ("information", "All 3 rate groups are present", [])
    ]
    assert check(
        "groups_conditions", "Rates of 0, 60, 120 and 180 kg/ha", RATES, RATE
    ) == [("error", "Rate 180 is missing", [])]
    assert check("groups_conditions", "Rates of 0 and 60 kg/ha", RATES, RATE) == [
        ("warning", "rate_kg_ha has 1 group that the methodology does not name", [4])
    ]


def test_levels_in_another_unit_are_not_compared():
    text = "Rates of 0, 60 and 120 t/ha"
    assert "t/ha" in reason("groups_conditions", text, RATES, RATE)


def test_named_groups():
    table = lines("fish,phase", [("F1", "Light"), ("F2", "dark"), ("F3", "light")])
    mappings = {"fish": "Fish", "phase": "Phase"}
    text = "Alternating light and dark phases"
    assert check("groups_conditions", text, table, mappings) == [
        ("information", "Both phase groups are present", [])
    ]
    assert check(
        "groups_conditions", "Light, dark and dim phases", table, mappings
    ) == [("error", "Phase dim is missing", [])]


def test_another_name_for_a_group_needs_review():
    table = lines("film,cover", [("F1", "glass"), ("F2", "polymer"), ("F3", "none")])
    mappings = {"film": "Film", "cover": "Cover"}
    text = "Glass, polymer and unprotected films"
    assert check("groups_conditions", text, table, mappings) == [
        (
            "needs_review",
            "Some cover groups have other names than in the methodology",
            [4],
        )
    ]


def test_groups_that_no_column_or_several_columns_hold():
    text = "Control and treated"
    table = lines("a,b", [("control", "control"), ("treated", "treated")])
    assert "No confirmed column" in reason("groups_conditions", text, RATES, RATE)
    assert "Several" in reason("groups_conditions", text, table, {"a": "A", "b": "B"})


def test_a_number_of_groups():
    text = "Two rates and one control"
    table = lines("plot,rate", [("P1", 0), ("P2", 5), ("P3", 10), ("P4", 5)])
    mappings = {"plot": "Plot", "rate": "Rate"}
    assert check("groups_conditions", text, table, mappings) == [
        ("information", "3 rate groups found, as required", [])
    ]
    assert check("groups_conditions", "Five rates", table, mappings) == [
        ("error", "3 rate groups found instead of 5", [])
    ]
    assert check("groups_conditions", "Two rates", table, mappings) == [
        ("warning", "3 rate groups found instead of 2", [])
    ]
    assert "clearly name" in reason("groups_conditions", "Two doses", table, mappings)


# Measurement frequency


SIZE = ("sample_size", "4 larvae")
LARVA = {"larva_id": "Larva", "minute": "Minute", "distance": "Distance"}
EVERY_MINUTE = "Distance recorded once per minute"


def larvae(skip=(), blank=()):
    rows = [
        (f"L{n}", minute, "" if (n, minute) in blank else 5)
        for n in range(1, 5)
        for minute in range(1, 7)
        if (n, minute) not in skip
    ]
    return lines("larva_id,minute,distance", rows)


def test_a_complete_schedule():
    assert check("measurement_frequency", EVERY_MINUTE, larvae(), LARVA, SIZE) == [
        ("information", "Measurements were recorded every minute", [])
    ]


@pytest.mark.parametrize(
    ("skip", "where"),
    [
        ([(3, 4), (3, 5), (3, 6)], "for minute 4 to 6"),
        ([(3, 2)], "for minute 2"),
        ([(3, 1), (3, 5)], "for minute 1 and 5"),
    ],
    ids=["stopped early", "in between", "started late"],
)
def test_missing_measurements_of_one_unit(skip, where):
    table = larvae(skip)
    assert check("measurement_frequency", EVERY_MINUTE, table, LARVA, SIZE) == [
        ("warning", f"Larva L3 has no records {where}", [])
    ]


def test_missing_measurements_of_several_units():
    # Three quarters of the larvae must have a time for it to count as planned.
    table = larvae([(3, 6), (2, 2)])
    assert check("measurement_frequency", EVERY_MINUTE, table, LARVA, SIZE) == [
        ("warning", "Measurements are missing for 2 of 4 larvae", [])
    ]


def test_a_time_that_only_some_units_have_was_not_planned_for_all():
    table = larvae([(1, 6), (2, 6)])
    [(severity, _, _)] = check(
        "measurement_frequency", EVERY_MINUTE, table, LARVA, SIZE
    )
    assert severity == "information"


def test_a_time_that_nobody_measured():
    table = larvae([(n, 3) for n in range(1, 5)])
    [(severity, title, _)] = check(
        "measurement_frequency", EVERY_MINUTE, table, LARVA, SIZE
    )
    assert (severity, title) == (
        "warning",
        "Measurements are missing for 4 of 4 larvae",
    )


def test_a_blank_value_is_not_a_missing_record():
    [(severity, title, _)] = check(
        "measurement_frequency", EVERY_MINUTE, larvae(blank=[(3, 4)]), LARVA, SIZE
    )
    assert severity == "needs_review"
    assert title.startswith("Measurements were recorded every minute, but")


def test_without_a_known_unit_repeated_times_leave_a_doubt():
    [(severity, _, _)] = check("measurement_frequency", EVERY_MINUTE, larvae(), LARVA)
    assert severity == "needs_review"


def days(*values, header="day"):
    return lines(header, [(value,) for value in values])


def every(text, *values):
    return check("measurement_frequency", text, days(*values), {"day": "Day"})


def test_dates_and_their_interval():
    dates = ["2026-05-01", "2026-05-08", "2026-05-15"]
    assert every("Once per week", *dates)[0][0] == "information"
    assert every("Every 7 days", *dates)[0][0] == "information"
    assert every("Every 7 days", *dates, "2026-05-29") == [
        ("warning", "No records between 2026-05-15 and 2026-05-29", [])
    ]


def test_the_stated_tolerance_is_used():
    dates = ["2026-05-01", "2026-05-09", "2026-05-15"]
    assert every("Every 7 days ± 1 day", *dates)[0][0] == "information"
    late = [*dates, "2026-05-24"]
    assert every("Every 7 days ± 1 day", *late) == [
        ("warning", "1 measurement was not taken every 7 days", [5])
    ]


def test_small_differences_need_review_if_no_tolerance_is_stated():
    dates = ["2026-05-01", "2026-05-09", "2026-05-15"]
    assert every("Every 7 days", *dates) == [
        ("needs_review", "2 measurements were not taken every 7 days", [3, 4])
    ]
    # Every 2 days instead of every 7 is clearly something else.
    assert every("Every 7 days", "2026-05-01", "2026-05-03")[0][0] == "warning"


def test_months_follow_the_calendar():
    text = "One survey per month"
    assert every(text, "2026-01-31", "2026-02-02", "2026-03-20")[0][0] == "information"
    assert every(text, "2026-01", "2026-02", "2026-04") == [
        ("warning", "No records between 2026-02 and 2026-04", [])
    ]


def test_numbers_can_count_another_unit():
    assert every("Every week", 0, 7, 14)[0][0] == "information"
    assert "exactly" in reason(
        "measurement_frequency", "Every month", days(0, 30, 60), {"day": "Day"}
    )


def test_when_a_frequency_cannot_be_checked():
    def why(text, content, mappings):
        return reason("measurement_frequency", text, content, mappings)

    dates = days("2026-05-01", "2026-05-02")
    assert "without a time of day" in why("Every 4 hours", dates, {"day": "Day"})
    assert "No confirmed column tells" in why("Every day", RATES, RATE)
    both = lines("day,harvested", [(1, "2026-05-01"), (2, "2026-05-02")])
    mappings = {"day": "Day", "harvested": "Harvest date"}
    assert "Several" in why("Every day", both, mappings)
    assert "fewer than two" in why("Every day", days(1, 1), {"day": "Day"})
    assert 'confirmed as "Mass"' in why(
        "Mass recorded every day", dates, {"day": "Day"}
    )


# Experiment duration


def duration(text, *values, header="day"):
    return check(
        "experiment_duration", text, days(*values, header=header), {header: "Day"}
    )


@pytest.mark.parametrize(
    ("text", "values"),
    [
        ("28 days", ["2026-05-01", "2026-05-29"]),  # 28 days later
        ("28 days", ["2026-05-01", "2026-05-28"]),  # the 28th day
        ("4 weeks", ["2026-05-01", "2026-05-29"]),
        ("Six months", ["2026-03", "2026-08"]),
        ("At least 10 days", ["2026-05-01", "2026-05-29"]),
        ("35 days", [0, 7, 35]),
        ("14 days", [1, 7, 14]),
        ("Two hours", ["2026-05-01 08:00", "2026-05-01 10:02"]),
    ],
)
def test_a_duration_that_matches(text, values):
    [(severity, title, rows)] = duration(text, *values)
    assert (severity, rows) == ("information", [])
    assert title.endswith("as required")


def test_a_duration_that_does_not_match():
    assert duration("35 days", 0, 7, 21) == [
        ("error", "The records end 14 days early", [])
    ]
    assert duration("4 weeks", "2026-05-01", "2026-05-29", "2026-06-02") == [
        ("error", "The records continue 4 days longer than planned", [4])
    ]


def test_days_after_the_start_need_no_first_day():
    header = "days_after_sowing"
    table = lines(header, [(42,), (44,), (42,), (44,)])
    assert check(
        "experiment_duration", "Harvest 42 days after sowing", table, {header: "Age"}
    ) == [("error", "The records continue 2 days longer than planned", [3, 5])]


def test_when_a_duration_cannot_be_checked():
    def why(content):
        return reason("experiment_duration", "28 days", content, {"day": "Day"})

    assert "does not start at 0 or 1" in why(days(12, 40))
    assert "same date" in why(days("2026-05-01", "2026-05-01"))


# Units


def units(text, header, variable="Height"):
    return check("measurement_units", text, lines(header, [(1,)]), {header: variable})


def test_the_unit_in_the_column_name():
    assert units("Height in cm", "height_cm") == [
        ("information", "Height is declared in cm, as required", [])
    ]
    assert units("Height in centimetres", "Height (cm)")[0][0] == "information"
    assert units("Height in cm", "height_mm") == [
        ("error", "Height is declared in mm instead of cm", [])
    ]
    assert units("Height in cm", "height") == [
        ("needs_review", "Height does not state its unit", [])
    ]
    # Another way of writing it, or another unit? No rule can tell.
    assert units("Height in mg/L", "height_g_l")[0][0] == "needs_review"


def test_a_general_name_means_every_variable_that_ends_with_it():
    table = lines("shoot_g,root_mg", [(1, 2)])
    mappings = {"shoot_g": "Shoot dry mass", "root_mg": "Root dry mass"}
    assert [
        f[:2] for f in check("measurement_units", "Dry mass in g", table, mappings)
    ] == [
        ("information", "Shoot dry mass is declared in g, as required"),
        ("error", "Root dry mass is declared in mg instead of g"),
    ]
    text = "Dry mass between 1 and 5 g"
    assert "could mean" in check_reason(text, table, mappings)


def check_reason(text, table, mappings):
    context = data(table, mappings)
    [found] = check_requirement(requirement("expected_ranges", text), context)
    assert found.severity.value == "needs_review"
    return found.evidence["Reason"]


def test_one_unknown_variable_does_not_stop_the_others():
    assert [f[0] for f in units("Mass in g and height in cm", "height_cm")] == [
        "needs_review", "information",
    ]  # fmt: skip


# Ranges


def ranges(text, *values, header="moisture_pct"):
    table = lines(header, [(value,) for value in values])
    return check("expected_ranges", text, table, {header: "Moisture"})


def test_values_outside_the_verified_range():
    text = "Moisture between 10% and 20% at harvest"
    assert ranges(text, 10, 20, "", 15) == [
        ("information", "All moisture values are in the verified range", [])
    ]
    assert ranges(text, 10, 31.5, 9.99) == [
        ("error", "2 moisture values are outside the verified range", [3, 4])
    ]
    assert ranges("Moisture at least 10%", 9, 500) == [
        ("error", "One moisture value is outside the verified range", [2])
    ]


def test_an_unknown_unit_is_never_assumed():
    text = "Moisture between 10% and 20%"
    assert ranges(text, 15, header="moisture")[0][0] == "needs_review"
    assert ranges(text, 25, header="moisture")[0][0] == "needs_review"
    table = lines("moisture_g", [(15,)])
    assert "says g" in check_reason(text, table, {"moisture_g": "Moisture"})


def test_values_that_cannot_be_read_leave_a_doubt():
    assert ranges("Moisture between 10% and 20%", 15, 16, "wet")[0][0] == "needs_review"
    assert "not numbers" in check_reason(
        "Moisture between 10% and 20%",
        "moisture_pct\nwet\ndry",
        {"moisture_pct": "Moisture"},
    )


# Unclear statements


@pytest.mark.parametrize(
    ("kind", "text"),
    [
        ("sample_size", "About 20 plots"),
        ("groups_conditions", "Control and five treatments"),
        ("measurement_frequency", "Measured regularly"),
        ("experiment_duration", "One season"),
        ("measurement_units", "SI units"),
        ("expected_ranges", "Values should be plausible"),
    ],
)
def test_an_unclear_statement_is_never_met_and_never_an_error(kind, text):
    assert "one thing" in reason(kind, text, RATES, RATE)


# Wording


def test_names_and_numbers_in_sentences():
    assert describe_name("grain_yield_t_ha") == "Grain yield"
    assert describe_name("pH") == "pH"
    assert describe_name("Height (cm)") == "Height"
    assert (in_text("Grain yield"), in_text("DNA mass"), in_text("pH")) == (
        "grain yield", "DNA mass", "pH",
    )  # fmt: skip
    assert listing(range(1, 14)) == "1, 2, 3, 4, 5, 6, 7, 8, 9, 10 and 3 more"
    assert [plural(w) for w in ("soil core", "larva", "assay", "box", "colony", "species")] == [
        "soil cores", "larvae", "assays", "boxes", "colonies", "species",
    ]  # fmt: skip
    for word in (
        "core",
        "larva",
        "assay",
        "box",
        "colony",
        "species",
        "biomass",
        "leaf",
    ):
        assert singular(plural(word)) == word


def test_names_with_the_same_words_are_the_same():
    assert key_of("Larva ID") == key_of("larvae") == key_of("larva_id")
    assert key_of("Plot number") != key_of("Subplot")
    assert key_of("ID") == ("id",)
