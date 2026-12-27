import type { DocumentCategory, MethodologyRef } from "./document";

export const DATASET_FORMATS = ["csv", "xlsx"] as const;
export type DatasetFormat = (typeof DATASET_FORMATS)[number];

export type DatasetStatus = "processing" | "processed" | "failed";

export interface Dataset {
  id: string;
  projectId: string;
  experimentId: string;
  name: string;
  description: string;
}

/** Every upload is a new version. Existing versions are never replaced. */
export interface DatasetVersion {
  datasetId: string;
  version: number;
  filename: string;
  format: DatasetFormat;
  sizeBytes: number;
  uploadedAt: string;
  status: DatasetStatus;
}

export interface DatasetVersionSummary extends DatasetVersion {
  name: string;
  experimentId: string;
  experimentName: string;
  isLatest: boolean;
}

/** An exact dataset version, as shown next to runs and uploads. */
export interface DatasetVersionRef {
  datasetId: string;
  name: string;
  version: number;
}

export interface RecentUpload extends DatasetVersionRef {
  filename: string;
  uploadedAt: string;
}

export type ColumnType = "number" | "date" | "text" | "mixed" | "empty";

export interface ColumnProfile {
  name: string;
  type: ColumnType;
  missing: number;
  unique: number;
  /** Declared or detected. Null when none was found. Values are never converted. */
  unit: string | null;
}

/** Null marks a missing value. It is shown as missing, never filled in. */
export type DataRow = (string | null)[];

/** What was found when the working copy was read. Nothing here changes the data. */
export interface DatasetInspection {
  rowCount: number;
  missingValues: number;
  duplicateRows: number;
  columns: ColumnProfile[];
  preview: DataRow[];
}

export const MAPPING_STATUSES = ["confirmed", "suggested", "needs_review", "unmapped"] as const;
export type MappingStatus = (typeof MAPPING_STATUSES)[number];

/** Links a dataset column to a variable named by the methodology. */
export interface ColumnMapping {
  column: string;
  variable: string | null;
  status: MappingStatus;
}

export type PreparationKind = "system" | "researcher" | "not_performed";

/** One line of the Transformation Log, including actions deliberately not taken. */
export interface PreparationEntry {
  id: string;
  kind: PreparationKind;
  description: string;
  occurredAt: string;
}

/** Supporting context for AI explanations. Never a validation rule. */
export interface ResearchPassage {
  id: string;
  documentId: string;
  filename: string;
  documentVersion: number;
  category: DocumentCategory;
  /** Page or section. */
  source: string;
  text: string;
  /** Why the passage was retrieved. */
  matchedTerms: string[];
  /** From 0 to 1. */
  relevance: number;
}

export interface ResearchSet {
  preparedAt: string;
  passages: ResearchPassage[];
}

export const READINESS_STEPS = [
  "inspection",
  "mappings",
  "preparation",
  "methodology",
  "research_set",
] as const;
export type ReadinessStep = (typeof READINESS_STEPS)[number];

export interface ReadinessItem {
  step: ReadinessStep;
  complete: boolean;
  detail: string;
}

/** Everything the Dataset Overview shows for one version. */
export interface DatasetOverview {
  dataset: DatasetVersionSummary;
  projectId: string;
  description: string;
  versions: number[];
  /** Null while processing, or when the file could not be read. */
  inspection: DatasetInspection | null;
  inspectionError: string | null;
  /** Verified methodology that applies to this experiment. */
  methodologies: MethodologyRef[];
  methodology: MethodologyRef | null;
  /** The newest document still waiting for the researcher's review, if there is one. */
  unverifiedMethodology: MethodologyRef | null;
  /** Variables the selected methodology requires. */
  variables: string[];
  mappings: ColumnMapping[];
  log: PreparationEntry[];
  researchSet: ResearchSet | null;
  readiness: ReadinessItem[];
}
