import type { DataRow, ResearchPassage } from "./dataset";
import type { MethodologyRef } from "./document";
import type { Severity, ValidationCheck, ValidationEngine, ValidationRunDetails } from "./validation";

export const REVIEW_STATUSES = [
  "not_reviewed",
  "reviewed",
  "action_required",
  "not_applicable",
] as const;
export type ReviewStatus = (typeof REVIEW_STATUSES)[number];

export interface EvidenceItem {
  label: string;
  value: string;
}

/** The verified requirement a methodology finding was checked against. */
export interface RequirementRef {
  statement: string;
  source: string | null;
  methodology: MethodologyRef;
}

/** Recorded by the Python engine. Only `reviewStatus` belongs to the researcher. */
export interface Finding {
  id: string;
  runId: string;
  check: ValidationCheck;
  engine: ValidationEngine;
  severity: Severity;
  title: string;
  description: string;
  /** Null when the finding is not about a single column. */
  column: string | null;
  /** Row numbers as shown in the working copy, counted from 1. */
  rows: number[];
  evidence: EvidenceItem[];
  rule: string;
  requirement: RequirementRef | null;
  reviewStatus: ReviewStatus;
}

export interface RunResults {
  run: ValidationRunDetails;
  experimentName: string;
  /** Empty until the run completes. */
  findings: Finding[];
}

export interface AffectedRows {
  columns: string[];
  rows: { number: number; values: DataRow }[];
}

export const FEEDBACK_RATINGS = ["helpful", "insufficient", "investigate"] as const;
export type FeedbackRating = (typeof FEEDBACK_RATINGS)[number];

export interface FeedbackInput {
  rating: FeedbackRating;
  note: string;
}

export interface ExplanationFeedback extends FeedbackInput {
  givenAt: string;
}

/** One saved version. Regenerating adds a version and never replaces one. */
export interface Explanation {
  id: string;
  findingId: string;
  version: number;
  generatedAt: string;
  /** The model that wrote it, shown to the researcher. */
  generatedBy: string;
  detected: string;
  significance: string;
  /** Possibilities only. Never confirmed facts. */
  causes: string[];
  investigations: string[];
  limitations: string[];
  /** The passages it could draw on, as they were when it was generated. */
  passages: ResearchPassage[];
  /** False when the Research Set holds too little to support the explanation. */
  sufficientEvidence: boolean;
  feedback: ExplanationFeedback | null;
}

export type ExplanationStatus = "not_generated" | "generating" | "completed" | "failed";

export interface FindingExplanations {
  findingId: string;
  /** The latest request. A failed one leaves earlier versions in place. */
  status: ExplanationStatus;
  failureReason: string | null;
  /** Newest first. */
  versions: Explanation[];
}

export interface RunExplanations extends RunResults {
  /** One entry per finding, in the same order. */
  explanations: FindingExplanations[];
}

/** The answer to a request for explanations. */
export interface RequestedExplanations extends RunExplanations {
  /** How many of the requested findings don't fit in what may be explained now. */
  leftOut: number;
}
