"""What is understood of requirements in words, and the statements that are suggested."""

import pytest

from app.database.models import DocumentPassage, RequirementType
from app.documents.statements import interpret, list_variables
from app.documents.suggestions import MAX_STATEMENT_CHARACTERS, suggest_requirements


def read(kind, statement):
    return interpret(RequirementType(kind), statement)


def size(count, of=None, per=None, group=None, is_minimum=False):
    return {"count": count, "of": of, "per": per, "group": group, "is_minimum": is_minimum}


def groups(*names, count=None, factor=None, unit=None):
    return {"groups": list(names), "count": count, "factor": factor, "unit": unit}


def interval(every, unit, *variables, tolerance=None):
    return {
        "every": every, "unit": unit, "tolerance": tolerance, "variables": list(variables),
    }  # fmt: skip


def units(**pairs):
    return {"units": [{"variable": v.replace("_", " "), "unit": u} for v, u in pairs.items()]}


def limits(variable, low, high, unit=None):
    return {"ranges": [{"variable": variable, "min": low, "max": high, "unit": unit}]}


# Every sample statement in the frontend's src/services/mock/sample-data.ts, and the two
# examples in its form.
FRONTEND = [
    ("sample_size", "20 plots: five nitrogen rates in four replicate blocks", size(20, "plots")),
    ("sample_size", "40 cores: two depths in each of 20 plots", size(40, "cores")),
    ("sample_size", "30 pots: five nitrogen rates with six replicates", size(30, "pots")),
    ("sample_size", "48 larvae: 24 from each of two clutches", size(48, "larvae")),
    ("sample_size", "Twelve fixed stations on every survey", size(12, "fixed stations", "survey")),
    ("sample_size", "24 samples per treatment group", size(24, "samples", "treatment group")),
    ("groups_conditions", "Nitrogen rates of 0, 60, 120, 180 and 240 kg/ha",
     groups("0", "60", "120", "180", "240", factor="Nitrogen rates", unit="kg/ha")),
    ("groups_conditions", "Alternating light and dark phases", groups("light", "dark")),
    ("groups_conditions", "Six caffeine concentrations and one vehicle control", groups(count=7)),
    ("groups_conditions", "Three relative humidity levels", groups(count=3)),
    ("groups_conditions", "Glass-glass, polymer and unprotected films",
     groups("Glass-glass", "polymer", "unprotected")),
    ("measurement_units", "Grain yield in t/ha and grain moisture in %",
     units(Grain_yield="t/ha", Grain_moisture="%")),
    ("measurement_units", "Nitrate in mg/kg", units(Nitrate="mg/kg")),
    ("measurement_units", "Dry mass in g", units(Dry_mass="g")),
    ("measurement_units", "Caffeine concentration in mg/L", units(Caffeine_concentration="mg/L")),
    ("measurement_units", "Power conversion efficiency in %", units(Power_conversion_efficiency="%")),
    ("expected_ranges", "Grain moisture between 10% and 20% at harvest",
     limits("Grain moisture", 10, 20, "%")),
    ("experiment_duration", "Harvest 42 days after sowing",
     {"amount": 42, "unit": "day", "is_minimum": False}),
    ("measurement_frequency", "Distance moved recorded once per minute",
     interval(1, "minute", "Distance moved")),
    ("measurement_frequency", "One survey per month on the ebb tide", interval(1, "month")),
    *(("required_variables", statement, {"variables": names}) for statement, names in [
        ("Plot, block, nitrogen rate, grain yield and grain moisture",
         ["Plot", "Block", "Nitrogen rate", "Grain yield", "Grain moisture"]),
        ("Core, plot, depth, nitrate and sampling date",
         ["Core", "Plot", "Depth", "Nitrate", "Sampling date"]),
        ("Pot, nitrogen rate, shoot dry mass and root dry mass",
         ["Pot", "Nitrogen rate", "Shoot dry mass", "Root dry mass"]),
        ("Larva, minute, phase and distance moved",
         ["Larva", "Minute", "Phase", "Distance moved"]),
        ("Well, caffeine concentration and mean distance",
         ["Well", "Caffeine concentration", "Mean distance"]),
        ("Station, survey month, depth, salinity, turbidity and dissolved oxygen",
         ["Station", "Survey month", "Depth", "Salinity", "Turbidity", "Dissolved oxygen"]),
        ("Film, relative humidity, hour and efficiency",
         ["Film", "Relative humidity", "Hour", "Efficiency"]),
        ("Film, encapsulation, day and efficiency",
         ["Film", "Encapsulation", "Day", "Efficiency"]),
        ("Plot, nitrogen rate, grain yield", ["Plot", "Nitrogen rate", "Grain yield"]),
    ]),
]  # fmt: skip


@pytest.mark.parametrize("kind, statement, expected", FRONTEND)
def test_statements_of_the_frontend(kind, statement, expected):
    assert read(kind, statement) == expected


@pytest.mark.parametrize(
    "kind, statement, expected",
    [
        ("sample_size", "At least 30 participants.", size(30, "participants", is_minimum=True)),
        ("sample_size", "n = 24", size(24)),
        ("sample_size", "Sample size of 1,200", size(1200)),
        ("sample_size", "15 in the control group", size(15, group="control")),
        ("required_variables", "pH; mRNA level\nplot", {"variables": ["pH", "mRNA level", "Plot"]}),
        ("groups_conditions", "Two groups: control and treated", groups("control", "treated", count=2)),
        ("groups_conditions", "Control", groups("Control")),
        ("measurement_frequency", "Every 2 days", interval(2, "day")),
        ("measurement_frequency", "Samples collected weekly", interval(1, "week")),
        ("measurement_frequency", "Height and leaf area every 2 weeks ± 1 week",
         interval(2, "week", "Height", "Leaf area", tolerance=1)),
        ("experiment_duration", "12 weeks", {"amount": 12, "unit": "week", "is_minimum": False}),
        ("experiment_duration", "At least 24 h", {"amount": 24, "unit": "hour", "is_minimum": True}),
        ("measurement_units", "Yield (kg ha-1), leaf area in cm²", units(Yield="kg ha-1", Leaf_area="cm²")),
        ("measurement_units", "Dose in mM", units(Dose="mM")),
        ("expected_ranges", "pH 6.5–7.5", limits("pH", 6.5, 7.5)),
        ("expected_ranges", "Temperature from -20 to -10 °C", limits("Temperature", -20, -10, "°C")),
        ("expected_ranges", "Humidity at most 60 %", limits("Humidity", None, 60, "%")),
        ("expected_ranges", "Humidity must be at least 40%", limits("Humidity", 40, None, "%")),
    ],
)  # fmt: skip
def test_other_ways_of_writing(kind, statement, expected):
    assert read(kind, statement) == expected


@pytest.mark.parametrize(
    "kind, statement",
    [
        ("sample_size", "Enough plants for each treatment"),
        ("sample_size", "5 plants in each of 4 plots"),  # 20, not 5
        ("sample_size", "2-4 plants per pot"),
        ("sample_size", "10 to 12 plants"),
        ("sample_size", "About 30 plants"),
        ("sample_size", "No more than 30 plants"),
        ("sample_size", "50% of the plots"),
        ("sample_size", "5 g samples"),
        ("sample_size", "0 plants"),
        ("sample_size", "2.5 plants"),
        ("required_variables", "All of the variables that table 2 lists for the harvest"),
        ("required_variables", ", ;"),
        ("groups_conditions", "Three groups: control and treated"),
        ("groups_conditions", "Control but not placebo"),
        ("groups_conditions", "Control and five treatments"),
        ("measurement_frequency", "Daily for one week, then weekly"),
        ("measurement_frequency", "Twice a day"),
        ("measurement_frequency", "Three times per week"),
        ("measurement_frequency", "Regularly"),
        ("measurement_frequency", "Every 2 weeks ± 1 day"),
        ("measurement_frequency", "Every hour except at night"),
        ("experiment_duration", "4 to 6 weeks"),
        ("experiment_duration", "4-6 weeks"),
        ("experiment_duration", "Until flowering"),
        ("experiment_duration", "About 6 weeks"),
        ("measurement_units", "pH and yield in t/ha"),
        ("measurement_units", "Nitrogen in soil"),
        ("measurement_units", "SI units"),
        ("expected_ranges", "Moisture between 20% and 10%"),
        ("expected_ranges", "Length between 5 mm and 2 cm"),
        ("expected_ranges", "Moisture is normal"),
        ("expected_ranges", "Moisture between 10 and 20% and yield above 5"),
        *((kind.value, "...") for kind in RequirementType),
    ],
)
def test_unclear_statements_are_not_guessed(kind, statement):
    assert read(kind, statement) is None


def test_variables_are_listed_once():
    assert list_variables("Plot, plot AND Plot.") == ["Plot"]


# Suggestions


def suggest(text, page=2, section="Methods"):
    return suggest_requirements([DocumentPassage(text=text, page=page, section=section)])


PLAN = (
    "A total of 60 plants were used. "
    "Three groups: control, low nitrogen and high nitrogen. "
    "Plant height (cm) and leaf area (cm²) were measured every 2 weeks ± 1 week. "
    "Soil pH was recorded weekly. "
    "The experiment lasted 12 weeks. "
    "Air temperature was kept between 20 and 25 °C. "
    "Relative humidity must not exceed 60%."
)


def test_suggestions_are_grouped_and_understood():
    suggestions = suggest(PLAN)
    assert [(s.kind.value, s.statement) for s in suggestions] == [
        ("sample_size", "Sample size of 60"),
        ("required_variables", "Plant height, leaf area and Soil pH"),
        ("groups_conditions", "Control, low nitrogen and high nitrogen"),
        ("measurement_frequency", "Plant height and leaf area every 2 weeks ± 1 week"),
        ("measurement_frequency", "Soil pH every week"),
        ("experiment_duration", "12 weeks"),
        ("measurement_units", "Plant height in cm and leaf area in cm²"),
        ("expected_ranges", "Air temperature between 20 and 25 °C"),
        ("expected_ranges", "Relative humidity at most 60 %"),
    ]
    assert {s.source for s in suggestions} == {"Page 2, Methods"}
    assert all(interpret(s.kind, s.statement) for s in suggestions)


@pytest.mark.parametrize(
    "page, section, source",
    [
        (3, None, "Page 3"),
        (None, "2.1 Design", "2.1 Design"),
        (None, None, "Document text"),  # never empty: that would mean "Added by you"
    ],
)
def test_sources(page, section, source):
    assert {s.source for s in suggest(PLAN, page, section)} == {source}


def test_long_lists_become_several_statements():
    names = [f"Concentration of compound {chr(65 + n)}{chr(65 + n)}" for n in range(20)]
    suggestions = suggest(" ".join(f"{name} was measured." for name in names))
    assert len(suggestions) > 1
    assert all(len(s.statement) <= MAX_STATEMENT_CHARACTERS for s in suggestions)
    assert [v for s in suggestions for v in list_variables(s.statement)] == names


def test_text_without_a_plan_gives_no_suggestions():
    assert suggest("Plants are green.") == []
    assert suggest(PLAN, section="Results") == []
