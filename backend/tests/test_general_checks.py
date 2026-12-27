"""The rules of General Data Validation."""

import datetime as dt
import io

import pytest
from test_datasets import make_xlsx

from app.checks.general import GENERAL_CHECKS, RULES, SUGGESTION, run_check
from app.checks.table import read_table
from app.dataset.names import display_names
from app.dataset.reading import locate_table, open_table


def load(content, file_type="csv"):
    content = content.encode() if isinstance(content, str) else content
    sheet, header = locate_table(io.BytesIO(content), file_type)
    with open_table(
        io.BytesIO(content), file_type, sheet_name=sheet, header_row=header
    ) as table:
        return read_table(table, display_names(table.header))


def column(name, *values):
    """A table with one column to look at, and one that makes every row different."""
    return load(
        "\n".join([f"row,{name}", *(f"r{i},{v}" for i, v in enumerate(values))])
    )


def check(name, table):
    """Severity, title and row numbers in the file."""
    return [
        (f.severity.value, f.title, [table.numbers[i] for i in f.rows])
        for f in run_check(name, table)
    ]


def one(name, table):
    [found] = run_check(name, table)
    return found


def quoted(values):
    return [f'"{value}"' for value in values]


def test_every_check_has_its_rule():
    assert GENERAL_CHECKS == tuple(RULES)


def test_a_clean_table_has_no_findings():
    table = load("plot,treatment,height_cm\nP1,control,5\nP2,light,6\nP3,control,7\n")
    assert [run_check(name, table) for name in GENERAL_CHECKS] == [[]] * 6


@pytest.mark.parametrize("name", GENERAL_CHECKS)
def test_problems_come_with_evidence_and_a_suggestion(name):
    lines = ["group,height_cm,efficiency (%),day"]
    lines += [
        f"{g},{h},{h},2026-05-0{d}"
        for g, h, d in zip("abcabcabcabc", range(5, 17), "111122221112")
    ]
    lines += ["A,,5,2026-05-03", "A,,5,2026-05-03", "a,x,400,03/04/2026"]
    found = run_check(name, load("\n".join(lines)))
    assert found
    for finding in found:
        assert finding.evidence[SUGGESTION]
        assert all(isinstance(value, str) for value in finding.evidence.values())
        assert finding.title and finding.description


# Missing data


def test_missing_values_over_five_percent_are_an_error():
    few = column("height_cm", *range(19), "")
    assert check("missing_data", few) == [
        ("warning", "Height is missing in 1 row", [21])
    ]
    assert one("missing_data", few).evidence["Missing values"] == "1 of 20 (5.0%)"
    many = column("height_cm", *range(18), "NA", " ")
    assert check("missing_data", many) == [
        ("error", "Height is missing in 2 rows", [20, 21])
    ]
    found = one("missing_data", many)
    assert found.description == "2 rows of 20 have no value for height_cm."
    assert found.evidence["Written as"] == "NA (1) and Blank (1)"


def test_only_the_usual_words_count_as_missing():
    words = ["NA", "n/a", "NaN", "null", "none", "missing", "0", "-"]
    [(_, _, rows)] = check("missing_data", column("note", *words))
    assert rows == [2, 3, 4, 5]


def test_an_unsaved_formula_result_is_missing():
    table = load(make_xlsx(S=[["id", "total"], ["a", 1], ["b", "=1+1"]]), "xlsx")
    found = one("missing_data", table)
    assert [table.numbers[i] for i in found.rows] == [3]
    assert found.evidence["Written as"] == "Excel formula without a saved result (1)"


def test_a_short_row_is_missing_its_last_values():
    table = load("a,b\n1,2\n3\n")
    assert check("missing_data", table) == [("error", "B is missing in 1 row", [3])]


# Row numbers


def test_rows_keep_their_number_in_the_file():
    """The header is row 1, so the first row of data is row 2. Blank rows count too."""
    table = load("plot,height_cm\nP1,5\n\nP2,\n")
    assert table.numbers == [2, 4]
    assert check("missing_data", table) == [
        ("error", "Height is missing in 1 row", [4])
    ]
    blank = [None, None]
    lower = make_xlsx(S=[blank, blank, ["plot", "h"], ["P1", 5], blank, ["P2", None]])
    table = load(lower, "xlsx")
    assert table.numbers == [4, 6]
    assert check("missing_data", table) == [("error", "H is missing in 1 row", [6])]


# Duplicates


def test_repeated_rows_are_found_wherever_they_are():
    table = load("a,b\n1,2\n3,4\n1,2\n")
    assert check("duplicate_records", table) == [
        ("error", "One row is repeated exactly", [2, 4])
    ]
    found = one("duplicate_records", table)
    assert found.description == "Rows 2 and 4 hold the same value in every column."
    assert found.evidence["Matching rows"] == "2 and 4"
    assert found.evidence["Extra copies"] == "1"


def test_several_sets_of_repeated_rows_are_one_finding():
    table = load("a,b\n1,2\n3,4\n1,2\n3,4\n1,2\n5,6\n")
    assert check("duplicate_records", table) == [
        ("error", "3 rows are repeated exactly", [2, 3, 4, 5, 6])
    ]
    evidence = one("duplicate_records", table).evidence
    assert evidence["Matching rows"] == "2, 4 and 6; 3 and 5"


def test_the_same_id_with_other_values_is_not_a_duplicate():
    assert not check("duplicate_records", load("plant,day\nP1,1\nP1,2\n"))


# Types and formats


def test_a_decimal_comma_is_explained_but_not_converted():
    table = column("yield", "4.1", '"7,12"', "3.9", "5.2")
    assert check("types_formats", table) == [
        ("error", "One yield value uses a decimal comma", [3])
    ]
    found = one("types_formats", table)
    assert found.evidence["Value"] == "7,12"
    assert found.evidence[SUGGESTION] == "If the comma marks decimals, write 7.12."
    assert table.columns[1].originals[1] == "7,12"
    assert table.columns[1].values[1] is None


def test_a_comma_before_three_digits_is_unclear():
    table = column("count", "900", '"1,234"', "950")
    assert check("types_formats", table) == [
        ("error", "One count value has a comma with an unclear meaning", [3])
    ]


def test_a_column_of_decimal_commas_is_not_called_wrong():
    table = column("yield", *quoted(["4,1", "3,9", "5,25"]), "6")
    [(severity, title, rows)] = check("types_formats", table)
    assert (severity, title) == ("needs_review", "Yield is written with commas")
    assert rows == [2, 3, 4]


def test_text_among_numbers():
    table = column("height_cm", 5, "tall", 6, "7 cm", 8, 9)
    assert check("types_formats", table) == [
        ("error", "2 height values are not numbers", [3, 5])
    ]
    assert one("types_formats", table).evidence["Values"] == "tall and 7 cm"


def test_labels_with_some_numbers_are_fine():
    assert not check("types_formats", column("treatment", "control", "5", "x", "10"))


def test_one_date_in_another_format():
    table = column("sampled_on", "2026-08-11", "2026-08-12", "12/08/2026", "2026-08-13")
    assert check("types_formats", table) == [
        ("error", "One sampled on value uses a different format", [4])
    ]
    evidence = one("types_formats", table).evidence
    assert evidence["Format of the other values"] == "2026-08-11"


@pytest.mark.parametrize(
    ("dates", "title", "rows"),
    [
        (
            ["03/04/2026", "05/04/2026"],
            "Day can be read as day/month or month/day",
            [2, 3],
        ),
        (["25/04/2026", "04/25/2026"], "Day mixes day/month and month/day", [2, 3]),
        (["2026-04-03", "3 April 2026"], "Day is written in several formats", [3]),
    ],
)
def test_unclear_dates_need_review(dates, title, rows):
    assert check("types_formats", column("day", *dates)) == [
        ("needs_review", title, rows)
    ]


def test_an_order_that_another_date_settles_is_clear():
    assert not check("types_formats", column("day", "03/04/2026", "25/04/2026"))


def test_an_impossible_date():
    table = column("day", "2026-02-27", "2026-02-30", "2026-02-28")
    assert check("types_formats", table) == [
        ("error", "One day value is not a valid date", [3])
    ]


def test_mixed_time_zones_need_review():
    table = column("at", "2026-02-27T10:00Z", "2026-02-27T11:00")
    [(severity, title, _)] = check("types_formats", table)
    assert (severity, title) == ("needs_review", "At only sometimes has a time zone")


def test_text_among_times():
    table = column("at", "08:30", "late", "09:15")
    assert check("types_formats", table) == [
        ("error", "One at value is not a time", [3])
    ]


# Range and logic


@pytest.mark.parametrize(
    ("name", "values", "title", "limit"),
    [
        (
            "distance_moved_mm",
            ["5", "-4.2"],
            "One distance moved value is negative",
            "0",
        ),
        (
            "efficiency_pct",
            ["18", "118.20"],
            "One efficiency value is above 100%",
            "100",
        ),
        (
            "Temperature (°C)",
            ["18", "-300"],
            "One temperature value is below absolute zero",
            "-273.15",
        ),
    ],
)
def test_impossible_values(name, values, title, limit):
    table = column(name, *values)
    assert check("range_logic", table) == [("error", title, [3])]
    assert limit in one("range_logic", table).evidence.values()


@pytest.mark.parametrize(
    "name",
    ["height_change_cm", "Δ mass (g)", "log_concentration", "temperature_c", "depth_cm",
     "net_mass_g", "position_x_mm", "charge"],
)  # fmt: skip
def test_columns_that_may_be_negative(name):
    assert not check("range_logic", column(name, "5", "-300"))


@pytest.mark.parametrize("name", ["efficiency", "soil_moisture_pct", "recovery_pct"])
def test_values_that_may_exceed_100(name):
    assert not check("range_logic", column(name, "5", "130"))


# Statistical anomalies


def test_a_far_value_needs_review_and_is_not_an_error():
    table = column("moisture_pct", *[f"14.{n}" for n in range(10)], "31.5")
    assert check("statistical_anomalies", table) == [
        ("needs_review", "One moisture value is far from the rest", [12])
    ]
    evidence = one("statistical_anomalies", table).evidence
    assert evidence["Value"] == "31.5"
    assert evidence["All other values"] == "14.0 to 14.9%"


def test_the_limit_is_three_interquartile_ranges():
    # The quartiles of 1 to 11 are 3.5 and 8.5, so the limits are -11.5 and 23.5.
    assert not check("statistical_anomalies", column("x", *range(1, 11), 23.5))
    # A last value above 11 doesn't move the quartiles.
    assert check("statistical_anomalies", column("x", *range(1, 11), 23.6))


@pytest.mark.parametrize(
    "values",
    [[1, 2, 3, 4, 500], [5] * 20 + [1, 2, 3, 500], [1, 2, 3, 4] * 5 + ["x"] * 3],
    ids=["too few values", "no spread", "text"],
)
def test_no_anomalies_without_a_basis(values):
    assert not check("statistical_anomalies", column("x", *values))


# Consistency


def test_labels_that_differ_in_capitals_or_spaces():
    table = column("depth", "bottom", "surface", "Bottom", "bottom", "surface")
    assert check("data_consistency", table) == [
        ("warning", "Depth is written as bottom and Bottom", [4])
    ]
    spaced = column("depth", "top", "top", " top")
    found = one("data_consistency", spaced)
    assert found.title == 'Depth is written as top and " top"'
    assert found.evidence[SUGGESTION] == "Write top everywhere."


def test_several_labels_in_different_spellings_are_one_finding():
    table = column("site", "north", "North", "south", "South", "north", "south")
    assert check("data_consistency", table) == [
        ("warning", "2 site labels are written in more than one way", [3, 5])
    ]


def test_similar_labels_need_review():
    table = column("treatment", "Treatment", "Control", "Treatmnet", "Treatment")
    assert check("data_consistency", table) == [
        (
            "needs_review",
            "Treatment has two similar labels, Treatment and Treatmnet",
            [4],
        )
    ]


def test_different_labels_are_left_alone():
    labels = ["Treated", "Untreated", "Group 1", "Group 2", "P01", "P02"]
    assert not check("data_consistency", column("group", *labels))


def test_a_group_with_another_date():
    rows = [
        f"{b}{p},{b},2026-08-0{6 if b == 4 else 4}" for b in range(1, 5) for p in "ab"
    ]
    table = load("\n".join(["plot,block,harvest_date", *rows]))
    assert check("data_consistency", table) == [
        ("warning", "Block 4 has a later harvest date than the rest", [8, 9])
    ]


def test_dates_that_vary_within_groups_are_fine():
    rows = [f"{b}{p},{b},2026-08-0{d}" for b in range(1, 5) for p, d in ("a4", "b6")]
    table = load("\n".join(["plot,block,harvest_date", *rows]))
    assert not check("data_consistency", table)


def test_excel_values_keep_their_type():
    day = dt.datetime(2026, 5, 1)
    rows = [["plot", "day", "height_cm"], *([f"P{n}", day, n] for n in range(1, 5))]
    table = load(make_xlsx(S=rows), "xlsx")
    assert [run_check(name, table) for name in GENERAL_CHECKS] == [[]] * 6
    assert table.columns[1].texts[0] == "2026-05-01"
