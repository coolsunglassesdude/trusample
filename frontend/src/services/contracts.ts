import type {
  ActivityEvent,
  ActivityType,
  AffectedRows,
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
  FeedbackInput,
  Project,
  ProjectBrainSummary,
  ProjectInput,
  ProjectStatistics,
  ProjectSummary,
  RecentUpload,
  ReportDetails,
  ReportSummary,
  ReportType,
  RequestedExplanations,
  RequirementDecision,
  RequirementInput,
  ResearchDocument,
  ReviewStatus,
  RunExplanations,
  RunResults,
  ValidationCheck,
  ValidationRunDetails,
  ValidationRunSummary,
  ValidationSetup,
  ValidationType,
} from "@/types";

/**
 * What the screens need from a backend, independent of how it is delivered.
 * These are frontend interfaces, not API endpoints: see docs/backend-integration.md.
 *
 * Documents, datasets, runs, explanations and reports are always asked for within their project.
 * An id that belongs to another project must fail with `not_found`, like one that does not exist.
 */
export interface Services {
  auth: AuthService;
  dashboard: DashboardService;
  projects: ProjectService;
  documents: DocumentService;
  datasets: DatasetService;
  validation: ValidationService;
  explanations: ExplanationService;
  reports: ReportService;
  activity: ActivityService;
}

export interface Credentials {
  email: string;
  password: string;
}

export interface Registration extends Credentials {
  name: string;
  /** The version of the terms that was shown and accepted. */
  termsVersion: number;
}

/** What the pages behind emailed links send. */
export interface LinkPassword {
  /** The key from the link. It works once and expires. */
  token: string;
  password: string;
}

export interface AccountDetails {
  name: string;
  email: string;
  /** Projects that only this person can open. They are deleted with the account. */
  ownProjects: number;
  /** Projects that others can open too. They stay when the account is deleted. */
  sharedProjects: number;
}

/** The numbers are those that were shown, so that nothing else is deleted. */
export interface AccountDeletion extends Pick<AccountDetails, "ownProjects" | "sharedProjects"> {
  password: string;
}

/**
 * Accounts. Each call resolves only after the backend confirms it. The session is a cookie that
 * scripts cannot read.
 */
export interface AuthService {
  /** False while no backend handles accounts. The screens then say so up front. */
  readonly available: boolean;
  signIn(credentials: Credentials): Promise<void>;
  /** Sends the verification email. The account exists once its link is confirmed. */
  signUp(registration: Registration): Promise<void>;
  /** Ends the session of this browser. Succeeds when there is none. */
  signOut(): Promise<void>;
  /** Must not reveal whether the address has an account. */
  requestPasswordReset(email: string): Promise<void>;
  /** Must not reveal whether the address has an account. */
  resendVerification(email: string): Promise<void>;
  /** Takes the password from the sign-up too, because anyone can sign up with any address. */
  confirmEmail(confirmation: LinkPassword): Promise<void>;
  /** Sets the new password and signs out everywhere. */
  resetPassword(reset: LinkPassword): Promise<void>;
  /** The account that is signed in. */
  getAccount(): Promise<AccountDetails>;
  /** Deletes everything or nothing. Fails when the password is wrong or the numbers changed. */
  deleteAccount(deletion: AccountDeletion): Promise<void>;
}

export interface DashboardOverview {
  statistics: {
    projects: number;
    datasets: number;
    validationRuns: number;
    /** Same rule as `ProjectStatistics.openFindings`, over all projects. */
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
  /** Deletes the project with everything in it, including original files. Cannot be undone. */
  remove(projectId: string): Promise<void>;
  listExperiments(projectId: string): Promise<Experiment[]>;
  addExperiment(projectId: string, input: ExperimentInput): Promise<Experiment>;
}

/** Receives the share of the file sent so far, from 0 to 1. */
export type ProgressListener = (fraction: number) => void;

export interface FileDownload {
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
  get(projectId: string, documentId: string): Promise<DocumentDetails>;
  /**
   * Resolves once the file is stored; processing continues afterwards.
   * A file with the same name, category and experiment becomes a new version.
   */
  upload(input: DocumentUpload, onProgress: ProgressListener): Promise<ResearchDocument>;
  /** Must keep requirement decisions the researcher has already made. */
  reprocess(projectId: string, documentId: string): Promise<DocumentDetails>;
  /** Must refuse documents that validation runs refer to. */
  remove(projectId: string, documentId: string): Promise<void>;
  downloadOriginal(projectId: string, documentId: string): Promise<FileDownload>;
  /** A document can have up to 200 confirmed requirements. Must refuse any more. */
  addRequirement(
    projectId: string,
    documentId: string,
    input: RequirementInput,
  ): Promise<DocumentDetails>;
  /** The same limit applies to confirming. */
  decideRequirement(
    projectId: string,
    documentId: string,
    requirementId: string,
    decision: RequirementDecision,
  ): Promise<DocumentDetails>;
  /** Makes confirmed requirements available to strict validation and locks this version. */
  verify(projectId: string, documentId: string): Promise<DocumentDetails>;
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
  projectId: string;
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
  downloadOriginal(projectId: string, datasetId: string, version: number): Promise<FileDownload>;
  getOverview(selection: DatasetSelection): Promise<DatasetOverview>;
  /** Rows of the working copy, in file order. Texts of more than 500 characters are cut. */
  listRows(
    projectId: string,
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
  getRun(projectId: string, runId: string): Promise<ValidationRunDetails>;
  /** Newest first, including runs still in progress. */
  listRuns(projectId: string): Promise<ValidationRunSummary[]>;
  getResults(projectId: string, runId: string): Promise<RunResults>;
  /** The first 200 working copy rows a finding refers to. `Finding.rows` has every number. */
  getAffectedRows(projectId: string, findingId: string): Promise<AffectedRows>;
  /** Records the researcher's status. The finding itself must stay as Python wrote it. */
  setReviewStatus(
    projectId: string,
    findingId: string,
    status: ReviewStatus,
  ): Promise<RunResults>;
}

export interface AiConsent {
  /** The version of the information that explanations need consent to now. */
  version: number;
  /** Null when this person has not agreed to that version. */
  givenAt: string | null;
}

export interface ExplanationService {
  /** Null when no consent is needed, because nothing is sent to anyone. */
  getConsent(): Promise<AiConsent | null>;
  /** Fails when `version` is not the current one, because something else was shown then. */
  giveConsent(version: number): Promise<AiConsent | null>;
  withdrawConsent(): Promise<AiConsent | null>;
  /** Only reads. Opening a run must never ask Claude for anything. */
  get(projectId: string, runId: string): Promise<RunExplanations>;
  /**
   * Asks Claude to explain these findings and returns while it is still working. Call it only
   * when the researcher asks. Findings that already have an explanation get a new version.
   * If the usage limit has no room for all of them, only as many as fit are explained.
   * The backend must refuse this without the person's consent.
   */
  generate(
    projectId: string,
    runId: string,
    findingIds: string[],
  ): Promise<RequestedExplanations>;
  /** Attached to one version. Changes neither the explanation nor the finding. */
  giveFeedback(
    projectId: string,
    explanationId: string,
    input: FeedbackInput,
  ): Promise<RunExplanations>;
}

export interface ReportService {
  /** Newest first, every version included. */
  list(projectId: string): Promise<ReportSummary[]>;
  get(projectId: string, reportId: string): Promise<ReportDetails>;
  /**
   * Returns while the report is still being written. A run that already has a report of this type
   * gets a new version. Must refuse reports with explanations when the run has none.
   */
  generate(projectId: string, runId: string, type: ReportType): Promise<ReportSummary>;
  /** The PDF, always with the content it had when it was generated. */
  download(projectId: string, reportId: string): Promise<FileDownload>;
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
