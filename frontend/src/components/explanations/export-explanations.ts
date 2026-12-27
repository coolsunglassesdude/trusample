import type { Explanation, Finding, RunExplanations } from "@/types";
import { saveFile } from "@/utils/files";
import { formatDateTime, pluralize } from "@/utils/format";
import { feedbackLabels, reviewStatusLabels, severityLabels } from "@/utils/labels";

const list = (items: string[]) => items.map((item) => `- ${item}`).join("\n");

function describe(finding: Finding, explanation: Explanation): string {
  const { passages, feedback } = explanation;
  const sources = passages.map(
    (passage) =>
      `${passage.filename} v${passage.documentVersion}, ${passage.source}: "${passage.text}"`,
  );
  const note = feedback?.note ? `: ${feedback.note}` : "";
  return [
    `## ${finding.title}`,
    `${finding.id}. Severity from Python: ${severityLabels[finding.severity].label}. Your review: ${reviewStatusLabels[finding.reviewStatus].label}.\nExplanation version ${explanation.version}, ${formatDateTime(explanation.generatedAt)}. Written by: ${explanation.generatedBy}.`,
    `### What was detected?\n${explanation.detected}`,
    `### Why does this matter?\n${explanation.significance}`,
    `### Possible causes (not confirmed)\n${list(explanation.causes)}`,
    `### Recommended investigations\n${list(explanation.investigations)}`,
    `### Evidence and limitations\n${list(explanation.limitations)}`,
    `### Research evidence\n${sources.length > 0 ? list(sources) : "No relevant passages were found."}`,
    ...(feedback ? [`### Your feedback\n${feedbackLabels[feedback.rating]}${note}`] : []),
  ].join("\n\n");
}

/** Saves the current version of every explanation as Markdown and returns how many there were. */
export function exportExplanations({ run, findings, explanations }: RunExplanations): number {
  const sections = findings.flatMap((finding, index) => {
    const latest = explanations[index].versions[0];
    return latest ? [describe(finding, latest)] : [];
  });
  const { dataset, methodology } = run;
  const heading = [
    `# AI explanations for run ${run.id}`,
    `Dataset: ${dataset.name} v${dataset.version}\nMethodology: ${methodology ? `${methodology.filename} v${methodology.version}` : "Not used"}\nProject: ${run.projectName}`,
    `${pluralize(sections.length, "explanation")} of ${pluralize(findings.length, "finding")}. The findings were detected by Python. The explanations suggest possibilities and are not confirmed facts.`,
  ];
  const content = `${[...heading, ...sections].join("\n\n")}\n`;
  saveFile(`${run.id}-explanations.md`, new Blob([content], { type: "text/markdown" }));
  return sections.length;
}
