import type {
  ActivityType,
  CheckStatus,
  ColumnType,
  DatasetStatus,
  DocumentCategory,
  DocumentStatus,
  ExplanationStatus,
  FeedbackRating,
  GeneralCheck,
  MappingStatus,
  PreparationKind,
  ProjectBrainStatus,
  ProjectStatus,
  ReadinessStep,
  ReportStatus,
  ReportType,
  RequirementKind,
  ReviewStatus,
  RunStatus,
  Severity,
  ValidationCheck,
  ValidationEngine,
  ValidationType,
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

export const columnTypeLabels: Record<ColumnType, string> = {
  number: "Number",
  date: "Date",
  text: "Text",
  mixed: "Mixed",
  empty: "Empty",
};

export const mappingStatusLabels: Record<MappingStatus, Label> = {
  confirmed: { label: "Confirmed", tone: "green" },
  suggested: { label: "Suggested", tone: "blue" },
  needs_review: { label: "Needs review", tone: "amber" },
  unmapped: { label: "Unmapped", tone: "neutral" },
};

export const readinessLabels: Record<ReadinessStep, string> = {
  inspection: "Dataset inspected",
  mappings: "Column mappings confirmed",
  preparation: "Preparation steps complete",
  methodology: "Methodology available",
  research_set: "Research Set prepared",
};

export const preparationKindLabels: Record<PreparationKind, string> = {
  system: "Automatic",
  researcher: "Researcher",
  not_performed: "Not performed",
};

export const engineLabels: Record<ValidationEngine, string> = {
  general: "General Data Validation",
  methodology: "Methodology Reference Validation",
};

export const validationTypeLabels: Record<ValidationType, string> = {
  both: "Both",
  general: "General only",
  methodology: "Methodology only",
};

const generalCheckLabels: Record<GeneralCheck, string> = {
  missing_data: "Missing data",
  duplicate_records: "Duplicate records",
  types_formats: "Data types and formats",
  range_logic: "Range and logical checks",
  statistical_anomalies: "Statistical anomalies",
  data_consistency: "Data consistency",
};

export const checkLabels: Record<ValidationCheck, string> = {
  ...generalCheckLabels,
  ...requirementKindLabels,
};

export const checkStatusLabels: Record<CheckStatus, string> = {
  waiting: "Waiting",
  running: "Running",
  completed: "Completed",
  not_completed: "Not completed",
};

export const severityLabels: Record<Severity, Label & { plural: string }> = {
  error: { label: "Error", plural: "Errors", tone: "red" },
  warning: { label: "Warning", plural: "Warnings", tone: "amber" },
  information: { label: "Information", plural: "Information", tone: "blue" },
  needs_review: { label: "Needs review", plural: "Needs review", tone: "neutral" },
};

export const reviewStatusLabels: Record<ReviewStatus, Label> = {
  not_reviewed: { label: "Not reviewed", tone: "neutral" },
  reviewed: { label: "Reviewed", tone: "green" },
  action_required: { label: "Action required", tone: "amber" },
  not_applicable: { label: "Not applicable", tone: "neutral" },
};

export const explanationStatusLabels: Record<ExplanationStatus, Label> = {
  not_generated: { label: "Not generated", tone: "neutral" },
  generating: { label: "Generating", tone: "blue" },
  completed: { label: "Generated", tone: "green" },
  failed: { label: "Failed", tone: "red" },
};

export const feedbackLabels: Record<FeedbackRating, string> = {
  helpful: "Helpful",
  insufficient: "Insufficient explanation",
  investigate: "Needs further investigation",
};

export const reportTypeLabels: Record<ReportType, { label: string; description: string }> = {
  validation: {
    label: "Validation Report",
    description: "The findings from Python and your review. No AI text.",
  },
  explanations: {
    label: "AI Explanation Report",
    description: "The current AI explanations and their research evidence.",
  },
  combined: {
    label: "Combined Research Data Quality Report",
    description: "Findings, your review, AI explanations and research evidence.",
  },
};

export const reportStatusLabels: Record<ReportStatus, Label> = {
  generating: { label: "Generating", tone: "blue" },
  ready: { label: "Ready", tone: "green" },
  failed: { label: "Failed", tone: "red" },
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
  explanations_requested: "AI explanations requested",
  report_generated: "Report generated",
};
