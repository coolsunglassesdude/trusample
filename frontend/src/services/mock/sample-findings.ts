import type { Severity, ValidationCheck } from "@/types";
import { versionKey } from "./sample-tables";

/**
 * SAMPLE DATA. Stands in for the Python validation engine. Each finding describes a flaw that was
 * placed in the matching table in sample-tables.ts. None of them is a scientific result.
 */
export interface FindingRecord {
  check: ValidationCheck;
  severity: Severity;
  title: string;
  /** The column concerned, or null when the finding covers the whole dataset. */
  column: string | null;
}

interface SampleResult {
  /** Methodology findings below were written for this document only. */
  methodologyId: string;
  /** Column to variable, as confirmed before the sample runs. */
  mappings: Record<string, string>;
  findings: FindingRecord[];
}

const finding = (
  check: ValidationCheck,
  severity: Severity,
  title: string,
  column: string | null = null,
): FindingRecord => ({ check, severity, title, column });

const yieldMappings = {
  plot: "Plot",
  block: "Block",
  nitrogen_rate_kg_ha: "Nitrogen rate",
  grain_yield_t_ha: "Grain yield",
  grain_moisture_pct: "Grain moisture",
};
const yieldFindings = [
  finding("statistical_anomalies", "needs_review", "One grain moisture value is far from the rest", "grain_moisture_pct"),
  finding("data_consistency", "warning", "Block 4 has a later harvest date than blocks 1 to 3", "harvest_date"),
  finding("sample_size", "information", "20 unique plots found, as required", "plot"),
  finding("groups_conditions", "information", "All five nitrogen rates are present", "nitrogen_rate_kg_ha"),
  finding("expected_ranges", "error", "One grain moisture value is outside the verified range", "grain_moisture_pct"),
];
const humidityMappings = {
  film_id: "Film",
  relative_humidity_pct: "Relative humidity",
  hour: "Hour",
  efficiency_pct: "Efficiency",
};
const humidityFindings = [
  finding("groups_conditions", "information", "All three humidity levels are present", "relative_humidity_pct"),
  finding("measurement_units", "information", "Efficiency is declared in %, as required", "efficiency_pct"),
];

const sampleResults: Record<string, SampleResult> = {
  "ds-wheat-yield@1": {
    methodologyId: "doc-wheat-protocol",
    mappings: yieldMappings,
    findings: [
      finding("missing_data", "error", "Grain yield is missing in 2 rows", "grain_yield_t_ha"),
      finding("duplicate_records", "error", "One row is repeated exactly"),
      finding("types_formats", "error", "One grain yield value uses a decimal comma", "grain_yield_t_ha"),
      ...yieldFindings,
    ],
  },
  "ds-wheat-yield@2": {
    methodologyId: "doc-wheat-protocol",
    mappings: yieldMappings,
    findings: [
      finding("missing_data", "warning", "Grain yield is missing in 1 row", "grain_yield_t_ha"),
      ...yieldFindings,
    ],
  },
  "ds-wheat-soil@1": {
    methodologyId: "doc-wheat-soil",
    mappings: {},
    findings: [
      finding("missing_data", "warning", "Nitrate is missing in 3 rows", "nitrate_n_mg_kg"),
      finding("types_formats", "error", "One sampling date uses a different format", "sampled_on"),
      finding("statistical_anomalies", "needs_review", "One nitrate value is far from the rest", "nitrate_n_mg_kg"),
      finding("sample_size", "information", "40 unique cores found, as required", "core"),
      finding("measurement_units", "information", "Nitrate is declared in mg/kg, as required", "nitrate_n_mg_kg"),
    ],
  },
  "ds-wheat-pot@1": {
    methodologyId: "doc-wheat-pot-plan",
    mappings: {},
    findings: [
      finding("missing_data", "warning", "Root dry mass is missing in 1 row", "root_dry_mass_g"),
      finding("statistical_anomalies", "needs_review", "One shoot dry mass value is far from the rest", "shoot_dry_mass_g"),
      finding("sample_size", "information", "30 unique pots found, as required", "pot"),
      finding("measurement_units", "information", "Dry mass is declared in g, as required", "shoot_dry_mass_g"),
      finding("experiment_duration", "error", "5 pots were harvested after day 42"),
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
      finding("missing_data", "warning", "Distance moved is missing in 5 rows", "distance_moved_mm"),
      finding("range_logic", "error", "One distance is negative", "distance_moved_mm"),
      finding("statistical_anomalies", "needs_review", "One distance is far from the rest", "distance_moved_mm"),
      finding("sample_size", "information", "48 unique larvae found, as required", "larva_id"),
      finding("groups_conditions", "information", "Light and dark phases are both present", "phase"),
      finding("measurement_frequency", "warning", "Larva L17 has no records for minutes 18 to 20", "minute"),
    ],
  },
  "ds-zebrafish-dose@1": {
    methodologyId: "doc-zebrafish-dose",
    mappings: {},
    findings: [
      finding("missing_data", "warning", "Mean distance is missing in 1 row", "mean_distance_mm"),
      finding("duplicate_records", "error", "One row is repeated exactly"),
      finding("groups_conditions", "information", "Six concentrations and the control are present", "caffeine_concentration_mg_l"),
      finding("measurement_units", "information", "Caffeine is declared in mg/L, as required", "caffeine_concentration_mg_l"),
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
      finding("missing_data", "warning", "Turbidity is missing in 4 rows", "turbidity_ntu"),
      finding("statistical_anomalies", "needs_review", "One turbidity value is far from the rest", "turbidity_ntu"),
      finding("data_consistency", "warning", "Depth is written as both bottom and Bottom", "depth"),
      finding("sample_size", "error", "Station S09 was not sampled in June", "station"),
      finding("measurement_frequency", "information", "One survey found for each month", "survey_month"),
    ],
  },
  "ds-perovskite-log@1": {
    methodologyId: "doc-perovskite-protocol",
    mappings: humidityMappings,
    findings: [
      finding("missing_data", "warning", "Efficiency is missing in 6 rows", "efficiency_pct"),
      finding("duplicate_records", "error", "One row is repeated exactly"),
      finding("range_logic", "error", "One efficiency value is above 100%", "efficiency_pct"),
      ...humidityFindings,
    ],
  },
  "ds-perovskite-log@2": {
    methodologyId: "doc-perovskite-protocol",
    mappings: humidityMappings,
    findings: [
      finding("missing_data", "warning", "Efficiency is missing in 2 rows", "efficiency_pct"),
      finding("statistical_anomalies", "needs_review", "One efficiency value is far from its neighbours", "efficiency_pct"),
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
      finding("missing_data", "warning", "Efficiency is missing in 1 row", "efficiency_pct"),
      finding("groups_conditions", "information", "All three encapsulation types are present", "encapsulation"),
    ],
  },
};

export function getSampleResult(datasetId: string, version: number): SampleResult | null {
  return sampleResults[versionKey(datasetId, version)] ?? null;
}
