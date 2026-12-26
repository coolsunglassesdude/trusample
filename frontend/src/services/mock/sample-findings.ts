import type { EvidenceItem, GeneralCheck, Severity, ValidationCheck } from "@/types";
import { versionKey } from "./sample-tables";

/**
 * SAMPLE DATA. Stands in for the Python validation engine. Each finding describes a flaw that was
 * placed in the matching table in sample-tables.ts. None of them is a scientific result.
 */
export interface FindingRecord {
  check: ValidationCheck;
  severity: Severity;
  title: string;
  description: string;
  /** The column concerned, or null when the finding covers the whole dataset. */
  column: string | null;
  /** Counted from 1. Empty when no single row is affected. */
  rows: number[];
  evidence: EvidenceItem[];
}

interface SampleResult {
  /** Methodology findings below were written for this document only. */
  methodologyId: string;
  /** Column to variable, as confirmed before the sample runs. */
  mappings: Record<string, string>;
  findings: FindingRecord[];
}

/** Methodology findings quote their verified requirement instead. */
export const generalRules: Record<GeneralCheck, string> = {
  missing_data:
    "Flags cells that are blank or hold NA, N/A, NaN or null. More than 5% of a column is an error, otherwise a warning.",
  duplicate_records: "Flags rows whose values all match an earlier row.",
  types_formats: "Flags values written in a different type or format from the rest of the column.",
  range_logic:
    "Flags values that cannot occur, such as a negative distance or an efficiency above 100%.",
  statistical_anomalies:
    "Flags values more than three interquartile ranges beyond the middle half of the column. The researcher decides whether they are errors.",
  data_consistency: "Flags labels, dates and groups that do not follow the pattern of the other rows.",
};

/** Builds the function that writes findings for one check. */
const writer =
  (check: ValidationCheck, severity: Severity) =>
  (
    title: string,
    column: string | null,
    rows: number[],
    description: string,
    evidence: Record<string, string>,
  ): FindingRecord => ({
    check,
    severity,
    title,
    description,
    column,
    rows,
    evidence: Object.entries(evidence).map(([label, value]) => ({ label, value })),
  });

const badFormat = writer("types_formats", "error");
const impossible = writer("range_logic", "error");
const unusual = writer("statistical_anomalies", "needs_review");
const inconsistent = writer("data_consistency", "warning");

const missing = (name: string, column: string, rows: number[], total: number) => {
  const share = (rows.length / total) * 100;
  const count = rows.length === 1 ? "1 row" : `${rows.length} rows`;
  return writer("missing_data", share > 5 ? "error" : "warning")(
    `${name} is missing in ${count}`,
    column,
    rows,
    `${count} of ${total} ${rows.length === 1 ? "has" : "have"} no value for ${column}.`,
    { "Missing values": `${rows.length} of ${total} (${share.toFixed(1)}%)` },
  );
};
const repeated = (rows: number[]) =>
  writer("duplicate_records", "error")(
    "One row is repeated exactly",
    null,
    rows,
    `Rows ${rows.join(" and ")} hold the same value in every column.`,
    { "Matching rows": rows.join(" and "), "Extra copies": "1" },
  );
const confirmed = (
  check: ValidationCheck,
  title: string,
  column: string,
  description: string,
  observed: string,
) => writer(check, "information")(title, column, [], description, { Observed: observed });

const range = (first: number, last: number) =>
  Array.from({ length: last - first + 1 }, (_, index) => first + index);

const yieldMappings = {
  plot: "Plot",
  block: "Block",
  nitrogen_rate_kg_ha: "Nitrogen rate",
  grain_yield_t_ha: "Grain yield",
  grain_moisture_pct: "Grain moisture",
};
/** Version 1 has one extra row, so the same flaws sit one row lower. */
const yieldFindings = (moistureRow: number) => [
  unusual(
    "One grain moisture value is far from the rest",
    "grain_moisture_pct",
    [moistureRow],
    `Row ${moistureRow} has a grain moisture of 31.5%, about twice the other values.`,
    { Value: "31.5", "All other values": "13.4 to 15.0" },
  ),
  inconsistent(
    "Block 4 has a later harvest date than blocks 1 to 3",
    "harvest_date",
    range(moistureRow, moistureRow + 4),
    "All five plots in block 4 were harvested two days after the other blocks.",
    { "Block 4": "2026-08-06", "Blocks 1 to 3": "2026-08-04" },
  ),
  confirmed(
    "sample_size",
    "20 unique plots found, as required",
    "plot",
    "The number of different plots matches the verified sample size.",
    "20 plots",
  ),
  confirmed(
    "groups_conditions",
    "All five nitrogen rates are present",
    "nitrogen_rate_kg_ha",
    "Every nitrogen rate named in the methodology appears in the dataset.",
    "0, 60, 120, 180 and 240",
  ),
  writer("expected_ranges", "error")(
    "One grain moisture value is outside the verified range",
    "grain_moisture_pct",
    [moistureRow],
    `Row ${moistureRow} has a grain moisture of 31.5%, above the verified maximum of 20%.`,
    { Value: "31.5", "Verified range": "10 to 20" },
  ),
];
const humidityMappings = {
  film_id: "Film",
  relative_humidity_pct: "Relative humidity",
  hour: "Hour",
  efficiency_pct: "Efficiency",
};
const humidityFindings = [
  confirmed(
    "groups_conditions",
    "All three humidity levels are present",
    "relative_humidity_pct",
    "The dataset holds three different humidity levels, as the methodology requires.",
    "25, 50 and 85",
  ),
  confirmed(
    "measurement_units",
    "Efficiency is declared in %, as required",
    "efficiency_pct",
    "The unit in the column name matches the verified unit.",
    "%",
  ),
];

const sampleResults: Record<string, SampleResult> = {
  "ds-wheat-yield@1": {
    methodologyId: "doc-wheat-protocol",
    mappings: yieldMappings,
    findings: [
      missing("Grain yield", "grain_yield_t_ha", [7, 14], 21),
      repeated([11, 12]),
      badFormat(
        "One grain yield value uses a decimal comma",
        "grain_yield_t_ha",
        [4],
        "Row 4 is written as 7,12 while the other values use a decimal point, so it was read as text.",
        { Value: "7,12", "Format of the other values": "Decimal point" },
      ),
      ...yieldFindings(17),
    ],
  },
  "ds-wheat-yield@2": {
    methodologyId: "doc-wheat-protocol",
    mappings: yieldMappings,
    findings: [missing("Grain yield", "grain_yield_t_ha", [7], 20), ...yieldFindings(16)],
  },
  "ds-wheat-soil@1": {
    methodologyId: "doc-wheat-soil",
    mappings: {},
    findings: [
      missing("Nitrate", "nitrate_n_mg_kg", [9, 22, 35], 40),
      badFormat(
        "One sampling date uses a different format",
        "sampled_on",
        [32],
        "Row 32 is written as 12/08/2026 while the other dates use year, month, day.",
        { Value: "12/08/2026", "Format of the other values": "2026-08-12" },
      ),
      unusual(
        "One nitrate value is far from the rest",
        "nitrate_n_mg_kg",
        [27],
        "Row 27 has a nitrate value of 96.4 mg/kg, more than four times the next highest value.",
        { Value: "96.4", "All other values": "4.5 to 20.4" },
      ),
      confirmed(
        "sample_size",
        "40 unique cores found, as required",
        "core",
        "The number of different cores matches the verified sample size.",
        "40 cores",
      ),
      confirmed(
        "measurement_units",
        "Nitrate is declared in mg/kg, as required",
        "nitrate_n_mg_kg",
        "The unit in the column name matches the verified unit.",
        "mg/kg",
      ),
    ],
  },
  "ds-wheat-pot@1": {
    methodologyId: "doc-wheat-pot-plan",
    mappings: {},
    findings: [
      missing("Root dry mass", "root_dry_mass_g", [10], 30),
      unusual(
        "One shoot dry mass value is far from the rest",
        "shoot_dry_mass_g",
        [18],
        "Row 18 has a shoot dry mass of 41.8 g, about twice the next highest value.",
        { Value: "41.8", "All other values": "9.7 to 21.0" },
      ),
      confirmed(
        "sample_size",
        "30 unique pots found, as required",
        "pot",
        "The number of different pots matches the verified sample size.",
        "30 pots",
      ),
      confirmed(
        "measurement_units",
        "Dry mass is declared in g, as required",
        "shoot_dry_mass_g",
        "The unit in the column name matches the verified unit.",
        "g",
      ),
      // Left without a column because days_after_sowing is not a mapped variable.
      writer("experiment_duration", "error")(
        "5 pots were harvested after day 42",
        null,
        range(26, 30),
        "Rows 26 to 30 record a harvest 44 days after sowing, two days later than the methodology states.",
        { "Recorded days": "44", "Verified duration": "42" },
      ),
    ],
  },
  "ds-zebrafish-track@1": {
    methodologyId: "doc-zebrafish-protocol",
    mappings: {
      larva_id: "Larva",
      minute: "Minute",
      phase: "Phase",
      distance_moved_mm: "Distance moved",
    },
    findings: [
      missing("Distance moved", "distance_moved_mm", [103, 104, 481, 612, 791], 957),
      impossible(
        "One distance is negative",
        "distance_moved_mm",
        [256],
        "Row 256 records a distance of -4.2 mm. A distance cannot be below zero.",
        { Value: "-4.2", "Lowest possible value": "0" },
      ),
      unusual(
        "One distance is far from the rest",
        "distance_moved_mm",
        [701],
        "Row 701 records 412.6 mm in one minute, almost three times the next highest value.",
        { Value: "412.6", "Next highest value": "141.9" },
      ),
      confirmed(
        "sample_size",
        "48 unique larvae found, as required",
        "larva_id",
        "The number of different larvae matches the verified sample size.",
        "48 larvae",
      ),
      confirmed(
        "groups_conditions",
        "Light and dark phases are both present",
        "phase",
        "Both phases named in the methodology appear in the dataset.",
        "light and dark",
      ),
      writer("measurement_frequency", "warning")(
        "Larva L17 has no records for minutes 18 to 20",
        "minute",
        [],
        "Every other larva has 20 records, one per minute. The last record for L17 is minute 17.",
        { "Records for L17": "17", "Records for other larvae": "20" },
      ),
    ],
  },
  "ds-zebrafish-dose@1": {
    methodologyId: "doc-zebrafish-dose",
    mappings: {},
    findings: [
      missing("Mean distance", "mean_distance_mm", [14], 29),
      repeated([6, 29]),
      confirmed(
        "groups_conditions",
        "Six concentrations and the control are present",
        "caffeine_concentration_mg_l",
        "The dataset holds the control and six different caffeine concentrations.",
        "0, 5, 10, 25, 50, 100 and 200",
      ),
      confirmed(
        "measurement_units",
        "Caffeine is declared in mg/L, as required",
        "caffeine_concentration_mg_l",
        "The unit in the column name matches the verified unit.",
        "mg/L",
      ),
    ],
  },
  "ds-estuary-water@1": {
    methodologyId: "doc-estuary-procedure",
    mappings: {
      station: "Station",
      survey_month: "Survey month",
      depth: "Depth",
      salinity_psu: "Salinity",
      turbidity_ntu: "Turbidity",
      dissolved_oxygen_mg_l: "Dissolved oxygen",
    },
    findings: [
      missing("Turbidity", "turbidity_ntu", [20, 48, 91, 122], 142),
      unusual(
        "One turbidity value is far from the rest",
        "turbidity_ntu",
        [105],
        "Row 105 has a turbidity of 148.0 NTU, more than seven times the next highest value.",
        { Value: "148.0", "All other values": "4.7 to 19.1" },
      ),
      inconsistent(
        "Depth is written as both bottom and Bottom",
        "depth",
        [64],
        "Row 64 uses a capital letter, so grouping by depth would treat it as a third level.",
        { Value: "Bottom", "Other spellings": "surface and bottom" },
      ),
      writer("sample_size", "error")(
        "Station S09 was not sampled in June",
        "station",
        [],
        "The June survey has records for 11 stations. S09 is the one without any.",
        { "Stations in June": "11", "Stations required": "12" },
      ),
      confirmed(
        "measurement_frequency",
        "One survey found for each month",
        "survey_month",
        "Every month from March to August 2026 has a survey.",
        "6 surveys in 6 months",
      ),
    ],
  },
  "ds-perovskite-log@1": {
    methodologyId: "doc-perovskite-protocol",
    mappings: humidityMappings,
    findings: [
      missing("Efficiency", "efficiency_pct", [15, 16, 17, 89, 172, 241], 301),
      repeated([300, 301]),
      impossible(
        "One efficiency value is above 100%",
        "efficiency_pct",
        [133],
        "Row 133 records an efficiency of 118.20%. An efficiency cannot be above 100%.",
        { Value: "118.20", "Highest possible value": "100" },
      ),
      unusual(
        "One efficiency value is far from the rest",
        "efficiency_pct",
        [133],
        "Row 133 records an efficiency of 118.20%, about six times the next highest value.",
        { Value: "118.20", "All other values": "15.87 to 19.61" },
      ),
      ...humidityFindings,
    ],
  },
  "ds-perovskite-log@2": {
    methodologyId: "doc-perovskite-protocol",
    mappings: humidityMappings,
    findings: [
      missing("Efficiency", "efficiency_pct", [74, 403], 600),
      unusual(
        "One efficiency value is far from the rest",
        "efficiency_pct",
        [351],
        "Row 351 records an efficiency of 4.10% for film H50-4 at hour 0. Four hours later it is 19.31%.",
        { Value: "4.10", "All other values": "13.03 to 19.51" },
      ),
      ...humidityFindings,
    ],
  },
  "ds-perovskite-encapsulation@1": {
    methodologyId: "doc-perovskite-design",
    mappings: {
      film_id: "Film",
      encapsulation: "Encapsulation",
      day: "Day",
      efficiency_pct: "Efficiency",
    },
    findings: [
      missing("Efficiency", "efficiency_pct", [45], 90),
      confirmed(
        "groups_conditions",
        "All three encapsulation types are present",
        "encapsulation",
        "Every encapsulation type named in the methodology appears in the dataset.",
        "glass-glass, polymer and none",
      ),
    ],
  },
};

export function getSampleResult(datasetId: string, version: number): SampleResult | null {
  return sampleResults[versionKey(datasetId, version)] ?? null;
}

/** Written when a run starts, because it depends on the researcher's mappings. */
export function unmappedVariable(variable: string): FindingRecord {
  return writer("required_variables", "error")(
    `No column is mapped to ${variable}`,
    null,
    [],
    `The methodology requires ${variable}, but no column was confirmed as ${variable} when this run started.`,
    { "Required variable": variable, "Mapped column": "None" },
  );
}
