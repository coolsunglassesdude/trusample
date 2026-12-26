import type { DatasetVersionRef } from "./dataset";
import type { MethodologyRef } from "./document";

export type RunStatus = "queued" | "running" | "completed" | "failed";

export const SEVERITIES = ["error", "warning", "information", "needs_review"] as const;
export type Severity = (typeof SEVERITIES)[number];

export type FindingCounts = Record<Severity, number>;

export interface ValidationRunSummary {
  id: string;
  projectId: string;
  projectName: string;
  experimentId: string;
  dataset: DatasetVersionRef;
  methodology: MethodologyRef | null;
  status: RunStatus;
  startedAt: string;
  /** Null until the run completes. A failed run has no counts. */
  findingCounts: FindingCounts | null;
}
