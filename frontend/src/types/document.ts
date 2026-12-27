export const DOCUMENT_CATEGORIES = ["methodology", "research_context"] as const;
export type DocumentCategory = (typeof DOCUMENT_CATEGORIES)[number];

/** Accepted file extensions. Research context may also be data. */
export const DOCUMENT_FORMATS: Record<DocumentCategory, readonly string[]> = {
  methodology: ["pdf", "docx", "txt"],
  research_context: ["pdf", "docx", "txt", "csv", "xlsx"],
};

export const DOCUMENT_STATUSES = ["processing", "processed", "needs_review", "failed"] as const;
export type DocumentStatus = (typeof DOCUMENT_STATUSES)[number];

/** One version of one uploaded file. A new version is a new record; old ones are kept. */
export interface ResearchDocument {
  id: string;
  projectId: string;
  /** Null means the document applies to the whole project. */
  experimentId: string | null;
  category: DocumentCategory;
  filename: string;
  version: number;
  sizeBytes: number;
  uploadedAt: string;
  status: DocumentStatus;
  failureReason: string | null;
  /** Only methodology is verified. Research context never becomes a validation rule. */
  verified: boolean | null;
}

export interface DocumentSummary extends ResearchDocument {
  experimentName: string | null;
  /** Runs that used this version. A document with runs must stay on record. */
  runCount: number;
}

/** Mirrors the methodology checks on the Validation screen. */
export const REQUIREMENT_KINDS = [
  "sample_size",
  "required_variables",
  "groups_conditions",
  "measurement_frequency",
  "experiment_duration",
  "measurement_units",
  "expected_ranges",
] as const;
export type RequirementKind = (typeof REQUIREMENT_KINDS)[number];

export type RequirementDecision = "pending" | "confirmed" | "rejected";

export interface MethodologyRequirement {
  id: string;
  kind: RequirementKind;
  statement: string;
  /** Page or section. Null when the researcher added the requirement. */
  source: string | null;
  decision: RequirementDecision;
}

export type RequirementInput = Pick<MethodologyRequirement, "kind" | "statement">;

export interface DocumentDetails extends DocumentSummary {
  requirements: MethodologyRequirement[];
}

/** An exact methodology version, as shown next to experiments and runs. */
export interface MethodologyRef {
  documentId: string;
  filename: string;
  version: number;
  verified: boolean;
}

export type ProjectBrainStatus = "empty" | "processing" | "needs_review" | "ready";

export interface ProjectBrainSummary {
  status: ProjectBrainStatus;
  totalDocuments: number;
  methodologyDocuments: number;
  contextDocuments: number;
}
