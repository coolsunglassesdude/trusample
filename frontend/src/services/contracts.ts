import type {
  ActivityEvent,
  ActivityType,
  DatasetVersionRef,
  DatasetVersionSummary,
  DocumentCategory,
  DocumentDetails,
  DocumentSummary,
  Experiment,
  ExperimentInput,
  ExperimentSummary,
  Project,
  ProjectBrainSummary,
  ProjectInput,
  ProjectStatistics,
  ProjectSummary,
  RecentUpload,
  RequirementDecision,
  RequirementInput,
  ResearchDocument,
  ValidationRunSummary,
} from "@/types";

/**
 * What the screens need from a backend, independent of how it is delivered.
 * These are frontend interfaces, not API endpoints: see docs/backend-integration.md.
 */
export interface Services {
  dashboard: DashboardService;
  projects: ProjectService;
  documents: DocumentService;
  datasets: DatasetService;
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
  listExperiments(projectId: string): Promise<Experiment[]>;
  addExperiment(projectId: string, input: ExperimentInput): Promise<Experiment>;
}

/** Receives the share of the file sent so far, from 0 to 1. */
export type ProgressListener = (fraction: number) => void;

export interface OriginalFile {
  filename: string;
  content: Blob;
}

export interface DocumentUpload {
  projectId: string;
  category: DocumentCategory;
  experimentId: string | null;
  file: File;
}

export interface DocumentService {
  list(projectId: string): Promise<DocumentSummary[]>;
  get(documentId: string): Promise<DocumentDetails>;
  /**
   * Resolves once the file is stored; processing continues afterwards.
   * A file with the same name, category and experiment becomes a new version.
   */
  upload(input: DocumentUpload, onProgress: ProgressListener): Promise<ResearchDocument>;
  /** Must keep requirement decisions the researcher has already made. */
  reprocess(documentId: string): Promise<DocumentDetails>;
  /** Must refuse documents that validation runs refer to. */
  remove(documentId: string): Promise<void>;
  downloadOriginal(documentId: string): Promise<OriginalFile>;
  addRequirement(documentId: string, input: RequirementInput): Promise<DocumentDetails>;
  decideRequirement(
    documentId: string,
    requirementId: string,
    decision: RequirementDecision,
  ): Promise<DocumentDetails>;
  /** Makes confirmed requirements available to strict validation and locks this version. */
  verify(documentId: string): Promise<DocumentDetails>;
}

export type DatasetTarget =
  | { kind: "new"; name: string; experimentId: string; description: string }
  | { kind: "version"; datasetId: string };

export interface DatasetUpload {
  projectId: string;
  target: DatasetTarget;
  file: File;
}

export interface DatasetService {
  /** Every version of every dataset, newest upload first. */
  list(projectId: string): Promise<DatasetVersionSummary[]>;
  /** Resolves once the file is stored; processing continues afterwards. Never overwrites. */
  register(input: DatasetUpload, onProgress: ProgressListener): Promise<DatasetVersionRef>;
  downloadOriginal(datasetId: string, version: number): Promise<OriginalFile>;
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
