import type { Explanation, ResearchPassage, ValidationCheck } from "@/types";
import { pluralize } from "@/utils/format";
import type { FindingRecord } from "./sample-findings";

/**
 * SAMPLE DATA. Prewritten text standing in for Claude. It is chosen by the kind of check and
 * knows nothing about the data beyond the finding itself.
 */
export const SAMPLE_AUTHOR = "Sample text (Claude is not connected)";

type Template = Pick<Explanation, "significance" | "causes" | "investigations">;

const templates: Record<ValidationCheck, Template> = {
  missing_data: {
    significance:
      "Missing values reduce the number of observations behind each average. If they cluster in one group, comparisons between groups can become biased.",
    causes: [
      "The measurement may not have been taken.",
      "The value may have been taken but not entered or exported.",
      "The instrument may have failed or lost the sample for a moment.",
    ],
    investigations: [
      "Check the original record or instrument log for the affected rows.",
      "See whether the gaps fall in one group, date or replicate.",
      "Decide how to treat the gaps, and record the reason before the analysis.",
    ],
  },
  duplicate_records: {
    significance:
      "A repeated row counts the same observation twice. That gives it extra weight and makes the sample look larger than it is.",
    causes: [
      "The row may have been copied by accident while the file was being edited.",
      "Two exports that overlap may have been joined.",
    ],
    investigations: [
      "Compare both rows with the original record.",
      "Confirm whether they describe one observation or two that happen to match.",
    ],
  },
  types_formats: {
    significance:
      "A value in a different format can be read wrongly or dropped by analysis software, often without a message.",
    causes: [
      "The value may have been typed by hand in another regional format.",
      "The file may combine exports from systems with different settings.",
    ],
    investigations: [
      "Confirm the intended value in the original record.",
      "Correct it in a new dataset version, so that this one stays as evidence.",
    ],
  },
  range_logic: {
    significance:
      "The value cannot describe a real measurement. If it stays in the analysis, it will distort averages and spread.",
    causes: [
      "It may be a typing or decimal point error.",
      "The instrument or software may write an error code as a number.",
      "A calculation earlier in the workflow may have used the wrong reference value.",
    ],
    investigations: [
      "Look up the raw reading for this row.",
      "Check the instrument documentation for special error values.",
      "Look at the neighbouring records for the same subject or sample.",
    ],
  },
  statistical_anomalies: {
    significance:
      "One extreme value can shift an average and widen its uncertainty. It can also be a real observation, so being unusual is not a reason to remove it.",
    causes: [
      "It may be a real but rare observation.",
      "It may be a typing, unit or decimal point error.",
      "The sample may have been contaminated, mislabelled or mixed up.",
    ],
    investigations: [
      "Compare the value with the original record.",
      "Look at the other measurements from the same sample.",
      "Run the analysis with and without the value and report both if they differ.",
    ],
  },
  data_consistency: {
    significance:
      "Records that do not follow the pattern can be grouped wrongly, or can hide a difference in how part of the data was collected.",
    causes: [
      "The records may have been entered by different people or at different times.",
      "Part of the work may have been done under other conditions.",
    ],
    investigations: [
      "Check the field or lab notes for the affected records.",
      "Decide whether the difference is a spelling matter or a real change in procedure.",
      "If the procedure changed, consider it in the analysis.",
    ],
  },
  sample_size: {
    significance:
      "With fewer samples than planned, real effects are harder to detect and the design may no longer be balanced.",
    causes: [
      "The sample may not have been collected.",
      "It may have been collected but left out of this file.",
      "It may be recorded under another label.",
    ],
    investigations: [
      "Check the collection log for the missing sample.",
      "Search the raw files for records under a different label.",
      "Note the gap in the methods or limitations if it cannot be filled.",
    ],
  },
  required_variables: {
    significance:
      "Without this variable, the dataset cannot be fully compared with the methodology and some checks cannot run.",
    causes: [
      "The column may exist under a name that was not recognised.",
      "The variable may be stored in another file.",
      "It may not have been recorded.",
    ],
    investigations: [
      "Look through the unmapped columns in Dataset Overview.",
      "If the variable is in another file, add it in a new dataset version.",
    ],
  },
  groups_conditions: {
    significance:
      "A missing or unexpected group means the planned comparison cannot be made as described.",
    causes: [
      "The group may be labelled differently.",
      "It may be stored in another file.",
    ],
    investigations: ["Compare the group labels with the methodology and the raw files."],
  },
  measurement_frequency: {
    significance:
      "Gaps in a series can hide changes over time and make subjects harder to compare.",
    causes: [
      "Recording may have stopped early.",
      "Tracking may have been lost for that subject.",
      "The last records may have been cut off during export.",
    ],
    investigations: [
      "Check the original recording for the missing period.",
      "Compare the end of the series with other subjects from the same session.",
      "Decide how to handle series of different lengths before the analysis.",
    ],
  },
  experiment_duration: {
    significance:
      "Samples taken at another time may differ because of age rather than treatment, which can mix up the two effects.",
    causes: [
      "The work may have been spread over several days for practical reasons.",
      "The date may have been entered wrongly.",
    ],
    investigations: [
      "Confirm the dates in the lab or field notes.",
      "Check whether all affected samples belong to one treatment.",
      "If they do, treat the comparison with that group with care.",
    ],
  },
  measurement_units: {
    significance: "Values in the wrong unit can be wrong by a constant factor.",
    causes: ["The column name may not match the unit that was recorded."],
    investigations: ["Compare a few values with the original record and its unit."],
  },
  expected_ranges: {
    significance:
      "The value lies outside the range your verified methodology allows, so it may not meet the conditions of the study.",
    causes: [
      "It may be a real measurement taken under unusual conditions.",
      "It may be a typing or decimal point error.",
      "The instrument may have needed calibration.",
    ],
    investigations: [
      "Look up the raw reading for the affected row.",
      "Check the calibration record for that day.",
      "Follow the methodology's rule for values outside the range, if it has one.",
    ],
  },
};

/** For findings that report a requirement as met. */
const requirementMet: Template = {
  significance:
    "The dataset matches this part of the verified methodology. It says nothing about the quality of the individual values.",
  causes: ["Nothing needs explaining, because the requirement was met."],
  investigations: ["No investigation is needed for this finding."],
};

export function writeSampleExplanation(
  finding: FindingRecord,
  passages: ResearchPassage[],
  researchSetPrepared: boolean,
): Pick<
  Explanation,
  "detected" | "significance" | "causes" | "investigations" | "limitations" | "sufficientEvidence"
> {
  let background =
    "No passage in the Research Set relates to this finding, so your research context does not support the possible causes.";
  if (!researchSetPrepared) {
    background =
      "No Research Set was prepared for this dataset version, so your research context could not be used.";
  } else if (passages.length > 0) {
    background = `${pluralize(passages.length, "passage")} from your research context ${passages.length === 1 ? "gives" : "give"} background. That is not verified methodology and does not confirm a cause.`;
  }
  return {
    ...(finding.severity === "information" ? requirementMet : templates[finding.check]),
    detected: finding.description,
    limitations: [
      "This rests on the finding and its recorded evidence, not on the full dataset.",
      background,
    ],
    sufficientEvidence: passages.length > 0,
  };
}
