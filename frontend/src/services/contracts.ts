import type {
  ActivityEvent,
  ActivityType,
  DataRow,
  DatasetOverview,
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
  ValidationCheck,
  ValidationRunDetails,
  ValidationRunSummary,
  ValidationSetup,
  ValidationType,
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
  validation: ValidationService;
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

/** One dataset version, read against one methodology version. */
export interface DatasetSelection {
  datasetId: string;
  version: number;
  /** Null lets the backend choose the methodology that fits best. */
  methodologyId: string | null;
}

export interface DatasetService {
  /** Every version of every dataset, newest upload first. */
  list(projectId: string): Promise<DatasetVersionSummary[]>;
  /** Resolves once the file is stored; processing continues afterwards. Never overwrites. */
  register(input: DatasetUpload, onProgress: ProgressListener): Promise<DatasetVersionRef>;
  downloadOriginal(datasetId: string, version: number): Promise<OriginalFile>;
  getOverview(selection: DatasetSelection): Promise<DatasetOverview>;
  /** Rows of the working copy, in file order. */
  listRows(
    datasetId: string,
    version: number,
    page: { page: number; pageSize: number },
  ): Promise<Page<DataRow>>;
  /** Records the researcher's choice. A null variable leaves the column unmapped. */
  setMapping(
    selection: DatasetSelection,
    column: string,
    variable: string | null,
  ): Promise<DatasetOverview>;
  /** Confirms every exact match at once. Uncertain matches are left for the researcher. */
  confirmSuggestedMappings(selection: DatasetSelection): Promise<DatasetOverview>;
  prepareResearchSet(selection: DatasetSelection): Promise<DatasetOverview>;
}

export interface ValidationRequest extends DatasetSelection {
  type: ValidationType;
  checks: ValidationCheck[];
}

export interface ValidationService {
  getSetup(selection: DatasetSelection): Promise<ValidationSetup>;
  /** Saves a new run and returns while it is still working. Never overwrites a run. */
  start(request: ValidationRequest): Promise<ValidationRunDetails>;
  getRun(runId: string): Promise<ValidationRunDetails>;
  /** Newest first, including runs still in progress. */
  listRuns(projectId: string): Promise<ValidationRunSummary[]>;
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
