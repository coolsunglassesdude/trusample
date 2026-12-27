import { StatusBadge } from "@/components/shared/badge";
import { includesExplanations, type ReportStatus, type ReportType } from "@/types";
import { reportStatusLabels } from "@/utils/labels";

/** Says at a glance whether a report holds AI text. */
export function ContentBadge({ type }: { type: ReportType }) {
  return includesExplanations(type) ? (
    <StatusBadge tone="blue">With AI explanations</StatusBadge>
  ) : (
    <StatusBadge tone="neutral">Without AI</StatusBadge>
  );
}

export function ReportStatusBadge({ status }: { status: ReportStatus }) {
  const { label, tone } = reportStatusLabels[status];
  return <StatusBadge tone={tone}>{label}</StatusBadge>;
}
