import type {
  ActivityEvent,
  ActivityType,
  Experiment,
  ExperimentInput,
  ExperimentSummary,
  Project,
  ProjectBrainSummary,
  ProjectInput,
  ProjectStatistics,
  ProjectSummary,
  RecentUpload,
  ValidationRunSummary,
} from "@/types";

/**
 * What the screens need from a backend, independent of how it is delivered.
 * These are frontend interfaces, not API endpoints: see docs/backend-integration.md.
 */
export interface Services {
  dashboard: DashboardService;
  projects: ProjectService;
  activity: ActivityService;
}

export interface DashboardOverview {
  statistics: {
    projects: number;
    datasets: number;
    validationRuns: number;
    issuesRequiringReview: number;
  };
  recentProjects: ProjectSummary[];
  recentActivity: ActivityEvent[];
  recentRuns: ValidationRunSummary[];
}

export interface DashboardService {
  getOverview(): Promise<DashboardOverview>;
}

export interface ProjectOverview {
  statistics: ProjectStatistics;
  experiments: ExperimentSummary[];
  brain: ProjectBrainSummary;
  recentUploads: RecentUpload[];
  recentRuns: ValidationRunSummary[];
  recentActivity: ActivityEvent[];
}

export interface ProjectService {
  list(): Promise<ProjectSummary[]>;
  get(projectId: string): Promise<Project>;
  getOverview(projectId: string): Promise<ProjectOverview>;
  create(input: ProjectInput): Promise<Project>;
  update(projectId: string, input: ProjectInput): Promise<Project>;
  addExperiment(projectId: string, input: ExperimentInput): Promise<Experiment>;
}

export interface ActivityQuery {
  projectId?: string;
  type?: ActivityType;
  page: number;
  pageSize: number;
}

export interface Page<T> {
  items: T[];
  total: number;
}

export interface ActivityService {
  list(query: ActivityQuery): Promise<Page<ActivityEvent>>;
}
