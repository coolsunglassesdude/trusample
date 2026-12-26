import type { ColumnMapping, DatasetVersionRef, DatasetVersionSummary } from "./dataset";
import type { MethodologyRef, RequirementKind } from "./document";
import { REQUIREMENT_KINDS } from "./document";

export const RUN_STATUSES = ["queued", "running", "completed", "failed"] as const;
export type RunStatus = (typeof RUN_STATUSES)[number];

export const SEVERITIES = ["error", "warning", "information", "needs_review"] as const;
export type Severity = (typeof SEVERITIES)[number];

export type FindingCounts = Record<Severity, number>;

export const VALIDATION_ENGINES = ["general", "methodology"] as const;
export type ValidationEngine = (typeof VALIDATION_ENGINES)[number];

export const VALIDATION_TYPES = ["both", "general", "methodology"] as const;
export type ValidationType = (typeof VALIDATION_TYPES)[number];

export const GENERAL_CHECKS = [
  "missing_data",
  "duplicate_records",
  "types_formats",
  "range_logic",
  "statistical_anomalies",
  "data_consistency",
] as const;
export type GeneralCheck = (typeof GENERAL_CHECKS)[number];

/** Methodology checks mirror the kinds of requirement a researcher can verify. */
export type ValidationCheck = GeneralCheck | RequirementKind;

export const ENGINE_CHECKS: Record<ValidationEngine, readonly ValidationCheck[]> = {
  general: GENERAL_CHECKS,
  methodology: REQUIREMENT_KINDS,
};

export function typeIncludes(type: ValidationType, engine: ValidationEngine): boolean {
  return type === "both" || type === engine;
}

export interface ValidationRunSummary {
  id: string;
  projectId: string;
  projectName: string;
  experimentId: string;
  dataset: DatasetVersionRef;
  /** Null when the run used General Data Validation only. */
  methodology: MethodologyRef | null;
  status: RunStatus;
  startedAt: string;
  /** Null until the run completes. A failed run has no counts. */
  findingCounts: FindingCounts | null;
}

export type CheckStatus = "waiting" | "running" | "completed" | "not_completed";

export interface CheckResult {
  check: ValidationCheck;
  engine: ValidationEngine;
  status: CheckStatus;
  /** Null until the check completes. */
  findingCounts: FindingCounts | null;
}

export interface ValidationRunDetails extends ValidationRunSummary {
  type: ValidationType;
  completedAt: string | null;
  failureReason: string | null;
  /** The checks that were enabled, in the order they run. */
  checks: CheckResult[];
  /** The confirmed mappings as they were when the run started. */
  mappings: Pick<ColumnMapping, "column" | "variable">[];
}

/** What can be validated for one dataset version and one methodology version. */
export interface ValidationSetup {
  dataset: DatasetVersionSummary;
  methodologies: MethodologyRef[];
  methodology: MethodologyRef | null;
  unverifiedMethodology: MethodologyRef | null;
  mappings: ColumnMapping[];
  /** Kinds of requirement the selected methodology covers. Others cannot be checked. */
  coveredRequirements: RequirementKind[];
  /** Why an engine cannot run, or null when it can. */
  blocked: Record<ValidationEngine, string | null>;
}
