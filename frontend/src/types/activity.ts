export const ACTIVITY_TYPES = [
  "project_created",
  "project_updated",
  "experiment_added",
  "document_uploaded",
  "document_deleted",
  "methodology_verified",
  "dataset_registered",
  "validation_completed",
  "validation_failed",
  "explanations_requested",
  "report_generated",
] as const;
export type ActivityType = (typeof ACTIVITY_TYPES)[number];

export interface ActivityEvent {
  id: string;
  type: ActivityType;
  projectId: string;
  projectName: string;
  /** What the event happened to: a filename, dataset version or run. */
  subject: string;
  occurredAt: string;
}
