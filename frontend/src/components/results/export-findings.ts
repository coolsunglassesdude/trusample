import type { RunResults } from "@/types";
import { toCsvText } from "@/utils/csv";
import { saveFile } from "@/utils/files";
import { checkLabels, engineLabels, reviewStatusLabels, severityLabels } from "@/utils/labels";

/** Saves every finding of the run as CSV, with the versions needed to trace it. */
export function exportFindings({ run, findings }: RunResults): void {
  const { dataset, methodology } = run;
  const header = [
    "Finding ID",
    "Run",
    "Dataset",
    "Methodology",
    "Severity",
    "Source",
    "Category",
    "Finding",
    "Description",
    "Column",
    "Rows",
    "Evidence",
    "Detection rule",
    "Verified requirement",
    "Review status",
  ];
  const rows = findings.map((finding) => [
    finding.id,
    run.id,
    `${dataset.name} v${dataset.version}`,
    methodology && `${methodology.filename} v${methodology.version}`,
    severityLabels[finding.severity].label,
    engineLabels[finding.engine],
    checkLabels[finding.check],
    finding.title,
    finding.description,
    finding.column,
    finding.rows.join(" "),
    finding.evidence.map((item) => `${item.label}: ${item.value}`).join("; "),
    finding.rule,
    finding.requirement?.statement ?? null,
    reviewStatusLabels[finding.reviewStatus].label,
  ]);
  // The byte order mark makes Excel read the file as UTF-8.
  const content = `\uFEFF${toCsvText([header, ...rows])}`;
  saveFile(`${run.id}-findings.csv`, new Blob([content], { type: "text/csv;charset=utf-8" }));
}
