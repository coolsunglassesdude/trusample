import type { CheckResult, CheckStatus, FindingCounts, ValidationCheck } from "@/types";
import { GENERAL_CHECKS } from "@/types";
import type { RunRecord } from "./database";
import type { FindingRecord } from "./sample-findings";

/** SIMULATED BACKEND. A run finishes one check at a time so that progress is visible. */
const CHECK_MS = 700;

export function runDeadline(run: RunRecord): number {
  return Date.parse(run.startedAt) + run.checks.length * CHECK_MS;
}

/** Findings have no ID of their own, so their place in the run gives them one. */
export function findingId(run: Pick<RunRecord, "id">, index: number): string {
  return `${run.id}-F${String(index + 1).padStart(2, "0")}`;
}

export function countFindings(findings: FindingRecord[]): FindingCounts {
  const counts = { error: 0, warning: 0, information: 0, needs_review: 0 };
  for (const { severity } of findings) counts[severity] += 1;
  return counts;
}

export function isGeneralCheck(check: ValidationCheck): boolean {
  return GENERAL_CHECKS.some((item) => item === check);
}

export function selectCheckResults(run: RunRecord): CheckResult[] {
  const finished = Math.floor((Date.now() - Date.parse(run.startedAt)) / CHECK_MS);
  const statusOf = (index: number): CheckStatus => {
    if (run.status === "completed" || (run.status === "running" && index < finished)) {
      return "completed";
    }
    if (run.status === "failed") return "not_completed";
    return run.status === "running" && index === finished ? "running" : "waiting";
  };
  return run.checks.map((check, index) => {
    const status = statusOf(index);
    return {
      check,
      engine: isGeneralCheck(check) ? "general" : "methodology",
      status,
      findingCounts:
        status === "completed"
          ? countFindings(run.findings.filter((finding) => finding.check === check))
          : null,
    };
  });
}
