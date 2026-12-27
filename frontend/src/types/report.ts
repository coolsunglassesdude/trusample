import type { DatasetVersionRef } from "./dataset";
import type { MethodologyRef } from "./document";

export const REPORT_TYPES = ["validation", "explanations", "combined"] as const;
export type ReportType = (typeof REPORT_TYPES)[number];

export type ReportStatus = "generating" | "ready" | "failed";

export interface ReportSummary {
  id: string;
  projectId: string;
  name: string;
  type: ReportType;
  /** Counts reports of the same type for the same run. Earlier versions are kept. */
  version: number;
  runId: string;
  dataset: DatasetVersionRef;
  /** Null when the run used General Data Validation only. */
  methodology: MethodologyRef | null;
  status: ReportStatus;
  requestedAt: string;
  completedAt: string | null;
  failureReason: string | null;
  /** Null until the PDF is ready. */
  sizeBytes: number | null;
}

/** One heading of a report with whatever stands below it, in this order. */
export interface ReportSection {
  level: 1 | 2 | 3;
  title: string;
  paragraphs?: string[];
  facts?: { label: string; value: string }[];
  items?: string[];
}

export interface ReportDetails extends ReportSummary {
  summary: string;
  /** The same content as the PDF. Empty until the report is ready. */
  sections: ReportSection[];
}

export function includesExplanations(type: ReportType): boolean {
  return type !== "validation";
}
