import type {
  ActivityType,
  DatasetStatus,
  DocumentCategory,
  DocumentStatus,
  ProjectBrainStatus,
  ProjectStatus,
  RequirementKind,
  RunStatus,
  Severity,
} from "@/types";

export type Tone = "green" | "amber" | "red" | "blue" | "neutral";

export interface Label {
  label: string;
  tone: Tone;
}

export const projectStatusLabels: Record<ProjectStatus, Label> = {
  active: { label: "Active", tone: "green" },
  paused: { label: "Paused", tone: "amber" },
  completed: { label: "Completed", tone: "neutral" },
};

export const runStatusLabels: Record<RunStatus, Label> = {
  queued: { label: "Queued", tone: "neutral" },
  running: { label: "Running", tone: "blue" },
  completed: { label: "Completed", tone: "green" },
  failed: { label: "Failed", tone: "red" },
};

export const brainStatusLabels: Record<ProjectBrainStatus, Label> = {
  empty: { label: "No documents", tone: "neutral" },
  processing: { label: "Processing", tone: "blue" },
  needs_review: { label: "Needs review", tone: "amber" },
  ready: { label: "Ready", tone: "green" },
};

export const documentCategoryLabels: Record<DocumentCategory, string> = {
  methodology: "Experimental Methodology",
  research_context: "Additional Research Context & Research Data",
};

export const documentStatusLabels: Record<DocumentStatus, Label> = {
  processing: { label: "Processing", tone: "blue" },
  processed: { label: "Processed", tone: "green" },
  needs_review: { label: "Needs review", tone: "amber" },
  failed: { label: "Processing failed", tone: "red" },
};

export const requirementKindLabels: Record<RequirementKind, string> = {
  sample_size: "Sample size",
  required_variables: "Required variables",
  groups_conditions: "Groups and conditions",
  measurement_frequency: "Measurement frequency",
  experiment_duration: "Experiment duration",
  measurement_units: "Measurement units",
  expected_ranges: "Expected ranges",
};

export const datasetStatusLabels: Record<DatasetStatus, Label> = {
  processing: { label: "Processing", tone: "blue" },
  processed: { label: "Completed", tone: "green" },
  failed: { label: "Failed", tone: "red" },
};

export const severityLabels: Record<Severity, Label & { plural: string }> = {
  error: { label: "Error", plural: "Errors", tone: "red" },
  warning: { label: "Warning", plural: "Warnings", tone: "amber" },
  information: { label: "Information", plural: "Information", tone: "blue" },
  needs_review: { label: "Needs review", plural: "Needs review", tone: "neutral" },
};

export const activityLabels: Record<ActivityType, string> = {
  project_created: "Project created",
  project_updated: "Project updated",
  experiment_added: "Experiment added",
  document_uploaded: "Document uploaded",
  document_deleted: "Document deleted",
  methodology_verified: "Methodology verified",
  dataset_registered: "Dataset registered",
  validation_completed: "Validation completed",
  validation_failed: "Validation failed",
  report_generated: "Report generated",
};
