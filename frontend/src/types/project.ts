import type { MethodologyRef } from "./document";
import type { RunStatus } from "./validation";

export const PROJECT_STATUSES = ["active", "paused", "completed"] as const;
export type ProjectStatus = (typeof PROJECT_STATUSES)[number];

export const RESEARCH_CATEGORIES = [
  "Agriculture",
  "Biology",
  "Chemistry",
  "Environmental Science",
  "Materials Science",
  "Medicine & Health",
  "Physics",
  "Psychology",
  "Other",
] as const;
export type ResearchCategory = (typeof RESEARCH_CATEGORIES)[number];

export interface Project {
  id: string;
  name: string;
  description: string;
  category: ResearchCategory;
  status: ProjectStatus;
  createdAt: string;
  updatedAt: string;
}

export type ProjectInput = Pick<Project, "name" | "description" | "category" | "status">;

export interface ProjectSummary extends Project {
  experimentCount: number;
  datasetCount: number;
  lastActivityAt: string;
}

export interface ProjectStatistics {
  experiments: number;
  datasets: number;
  validationRuns: number;
  /** Unresolved findings in the latest completed run of each dataset. */
  openFindings: number;
}

export interface Experiment {
  id: string;
  projectId: string;
  name: string;
  description: string;
  createdAt: string;
}

export type ExperimentInput = Pick<Experiment, "name" | "description">;

export interface ExperimentSummary extends Experiment {
  methodology: MethodologyRef | null;
  datasetCount: number;
  latestRunStatus: RunStatus | null;
}
