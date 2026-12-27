import {
  type Explanation,
  type Finding,
  type FindingExplanations,
  includesExplanations,
  type ReportDetails,
  type ReportSection,
  type ReportType,
  type ResearchPassage,
  SEVERITIES,
} from "@/types";
import { formatBytes, formatDateTime, pluralize } from "@/utils/format";
import {
  checkLabels,
  documentCategoryLabels,
  engineLabels,
  feedbackLabels,
  reportTypeLabels,
  reviewStatusLabels,
  severityLabels,
  validationTypeLabels,
} from "@/utils/labels";
import type { MockDatabase, ReportRecord } from "./database";
import { selectResults } from "./findings";
import { createPdf } from "./pdf";
import { countFindings } from "./progress";
import { createSampleTable } from "./sample-tables";

/** SIMULATED BACKEND. Collects what a report says from the stored records, and nothing else. */

const describePassage = (passage: ResearchPassage) =>
  `${passage.filename} v${passage.documentVersion}, ${passage.source}`;

function describeFinding(finding: Finding): ReportSection {
  const { requirement } = finding;
  return {
    level: 2,
    title: finding.title,
    paragraphs: [finding.description],
    facts: [
      { label: "Finding ID", value: finding.id },
      { label: "Severity", value: severityLabels[finding.severity].label },
      {
        label: "Source",
        value: `${engineLabels[finding.engine]}, ${checkLabels[finding.check]}`,
      },
      { label: "Affected column", value: finding.column ?? "Not limited to one column" },
      ...(finding.rows.length > 0
        ? [{ label: "Affected rows", value: finding.rows.join(", ") }]
        : []),
      ...finding.evidence,
      { label: "Detection rule", value: finding.rule },
      ...(requirement
        ? [
            {
              label: "Verified requirement",
              value: `${requirement.statement} (${requirement.source ?? "added by the researcher"})`,
            },
          ]
        : []),
      { label: "Researcher review", value: reviewStatusLabels[finding.reviewStatus].label },
    ],
  };
}

function describeExplanation(finding: Finding, explanation: Explanation): ReportSection[] {
  const { feedback, passages } = explanation;
  return [
    {
      level: 2,
      title: finding.title,
      facts: [
        { label: "Finding ID", value: finding.id },
        { label: "Severity from Python", value: severityLabels[finding.severity].label },
        {
          label: "Explanation",
          value: `Version ${explanation.version}, ${formatDateTime(explanation.generatedAt)}`,
        },
        { label: "Written by", value: explanation.generatedBy },
        ...(feedback
          ? [
              {
                label: "Researcher feedback",
                value: `${feedbackLabels[feedback.rating]}${feedback.note ? `: ${feedback.note}` : ""}`,
              },
            ]
          : []),
      ],
    },
    { level: 3, title: "What was detected?", paragraphs: [explanation.detected] },
    { level: 3, title: "Why does this matter?", paragraphs: [explanation.significance] },
    { level: 3, title: "Possible causes (not confirmed)", items: explanation.causes },
    { level: 3, title: "Recommended investigations", items: explanation.investigations },
    {
      level: 3,
      title: "Evidence and limitations",
      items: [
        ...explanation.limitations,
        ...passages.map((passage) => `Source: ${describePassage(passage)}`),
      ],
    },
  ];
}

function describeSources(explained: Explanation[]): ReportSection[] {
  const passages = new Map(
    explained.flatMap((item) => item.passages).map((passage) => [passage.id, passage]),
  );
  if (passages.size === 0) {
    return [
      {
        level: 1,
        title: "Research evidence",
        paragraphs: ["No relevant passages were found in the Research Set."],
      },
    ];
  }
  return [
    {
      level: 1,
      title: "Research evidence",
      paragraphs: [
        "Background from the project's Research Set. It is not verified methodology and was not used as a validation rule.",
      ],
    },
    ...[...passages.values()].map(
      (passage): ReportSection => ({
        level: 2,
        title: describePassage(passage),
        paragraphs: [passage.text],
        facts: [{ label: "Source type", value: documentCategoryLabels[passage.category] }],
      }),
    ),
  ];
}

interface ReportRequest {
  id: string;
  type: ReportType;
  version: number;
  runId: string;
  requestedAt: string;
}

type ReportContent = Pick<
  ReportDetails,
  "projectId" | "name" | "dataset" | "methodology" | "summary" | "sections"
>;

/** Reads the records once. Later reviews or explanations do not change a saved report. */
export function writeReport(
  db: MockDatabase,
  projectId: string,
  { id, type, version, runId, requestedAt }: ReportRequest,
  explanations: FindingExplanations[],
): ReportContent & { sizeBytes: number } {
  const { run, findings, experimentName } = selectResults(db, projectId, runId);
  const { dataset, methodology } = run;
  const project = db.projects.find((item) => item.id === run.projectId);
  const file = db.datasetVersions.find(
    (item) => item.datasetId === dataset.datasetId && item.version === dataset.version,
  );
  const table = createSampleTable(dataset.datasetId, dataset.version);
  const counts = countFindings(findings);
  const withExplanations = includesExplanations(type);
  const latest = findings.flatMap((finding) => {
    const explanation = explanations.find((item) => item.findingId === finding.id)?.versions[0];
    return explanation ? [{ finding, explanation }] : [];
  });
  const totals = SEVERITIES.map((severity) => ({
    label: severityLabels[severity].plural,
    value: String(counts[severity]),
  }));
  const unreviewed = findings.filter((item) => item.reviewStatus === "not_reviewed").length;
  const explained = `${latest.length} of ${pluralize(findings.length, "finding")} ${latest.length === 1 ? "has" : "have"} an AI explanation.`;

  const sections: ReportSection[] = [
    {
      level: 1,
      title: "About this report",
      paragraphs: [
        "SAMPLE REPORT. The data, findings and any explanations are invented for demonstration and are not scientific results.",
      ],
      facts: [
        { label: "Report", value: `${id}, version ${version}` },
        { label: "Requested", value: formatDateTime(requestedAt) },
        { label: "Project", value: project?.name ?? run.projectName },
        { label: "Research category", value: project?.category ?? "Not recorded" },
        { label: "Experiment", value: experimentName },
        { label: "AI explanations", value: withExplanations ? "Included" : "Not included" },
      ],
    },
    {
      level: 1,
      title: "Dataset",
      facts: [
        { label: "Dataset", value: `${dataset.name} v${dataset.version}` },
        ...(file
          ? [
              { label: "File", value: `${file.filename}, ${formatBytes(file.sizeBytes)}` },
              { label: "Uploaded", value: formatDateTime(file.uploadedAt) },
            ]
          : []),
        ...(table
          ? [
              {
                label: "Contents",
                value: `${pluralize(table.rows.length, "row")}, ${pluralize(table.columns.length, "column")}`,
              },
            ]
          : []),
      ],
    },
    {
      level: 1,
      title: "Validation run",
      facts: [
        { label: "Run", value: run.id },
        { label: "Validation type", value: validationTypeLabels[run.type] },
        {
          label: "Methodology",
          value: methodology ? `${methodology.filename} v${methodology.version}` : "Not used",
        },
        { label: "Started", value: formatDateTime(run.startedAt) },
        ...(run.completedAt
          ? [{ label: "Finished", value: formatDateTime(run.completedAt) }]
          : []),
        {
          label: "Checks",
          value: run.checks.map((item) => checkLabels[item.check]).join(", "),
        },
        ...(run.mappings.length > 0
          ? [
              {
                label: "Column mapping",
                value: run.mappings.map((item) => `${item.column} is ${item.variable}`).join("; "),
              },
            ]
          : []),
      ],
    },
    { level: 1, title: "Findings by severity", facts: totals },
  ];

  if (type !== "explanations") {
    sections.push(
      {
        level: 1,
        title: "Validation findings",
        paragraphs: [
          findings.length === 0
            ? "The enabled checks found nothing to report. This does not prove that the data is correct."
            : "Detected by Python and shown as recorded. The review status is the researcher's own.",
        ],
      },
      ...findings.map(describeFinding),
    );
  }
  if (withExplanations) {
    sections.push(
      {
        level: 1,
        title: "AI explanations",
        paragraphs: [
          `${explained} Explanations suggest possibilities and are not confirmed facts. They do not change the findings.`,
        ],
      },
      ...latest.flatMap(({ finding, explanation }) => describeExplanation(finding, explanation)),
      ...describeSources(latest.map((item) => item.explanation)),
    );
  }

  const name = `${reportTypeLabels[type].label}: ${dataset.name} v${dataset.version}`;
  const breakdown = SEVERITIES.map((severity) => {
    const { label, plural } = severityLabels[severity];
    return `${counts[severity]} ${(counts[severity] === 1 ? label : plural).toLowerCase()}`;
  }).join(", ");
  return {
    projectId: run.projectId,
    name,
    dataset,
    methodology,
    summary: `${pluralize(findings.length, "finding")}: ${breakdown}. ${unreviewed} not reviewed yet.${withExplanations ? ` ${explained}` : ""}`,
    sections,
    sizeBytes: renderReport({ id, name, version, sections }).size,
  };
}

export function renderReport({
  id,
  name,
  version,
  sections,
}: Pick<ReportRecord, "id" | "name" | "version" | "sections">): Blob {
  return createPdf(name, `TruSample ${id} v${version}, sample data`, sections);
}
