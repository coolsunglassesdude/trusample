import type { MethodologyRef } from "./document";
import type { RunStatus } from "./validation";

/**
 * Active: work is under way. Paused: on hold, expected to continue. Completed: work has ended.
 * A status only informs. It never locks a project or hides its data.
 */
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
  /**
   * Findings that still need the researcher: errors, warnings and needs-review findings in the
   * latest completed run of each dataset. Information findings never count.
   */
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
