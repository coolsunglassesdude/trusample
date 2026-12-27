import type {
  ActivityEvent,
  Dataset,
  DatasetVersion,
  Experiment,
  Explanation,
  MethodologyRequirement,
  PreparationKind,
  Project,
  ReportDetails,
  ResearchDocument,
  ResearchSet,
  ReviewStatus,
  RunStatus,
  ValidationCheck,
  ValidationRunDetails,
  ValidationType,
} from "@/types";
import { settleProcessing } from "./processing";
import type { FindingRecord } from "./sample-findings";

/** SIMULATED BACKEND. Records live in this browser's storage and nowhere else. */

export interface RunRecord {
  id: string;
  projectId: string;
  experimentId: string;
  datasetId: string;
  datasetVersion: number;
  methodologyId: string | null;
  type: ValidationType;
  checks: ValidationCheck[];
  mappings: ValidationRunDetails["mappings"];
  status: RunStatus;
  startedAt: string;
  completedAt: string | null;
  failureReason: string | null;
  /** Kept back until the run completes, and never changed afterwards. */
  findings: FindingRecord[];
}

/** Kept apart from the finding, so a review can never alter it. */
export interface ReviewRecord {
  findingId: string;
  status: ReviewStatus;
}

export type ExplanationRecord = Explanation & { runId: string };

/** The latest failed request for a finding. Cleared when it is tried again. */
export interface ExplanationFailure {
  findingId: string;
  reason: string;
  failedAt: string;
}

/** A researcher's decision about one column. Null means deliberately not mapped. */
export interface MappingRecord {
  datasetId: string;
  version: number;
  methodologyId: string;
  column: string;
  variable: string | null;
}

export interface PreparationRecord {
  id: string;
  datasetId: string;
  version: number;
  kind: PreparationKind;
  description: string;
  occurredAt: string;
}

export type ResearchSetRecord = ResearchSet & { datasetId: string; version: number };

/** The content is saved with the report, so it can never drift from what was generated. */
export type ReportRecord = Omit<ReportDetails, "sizeBytes"> & {
  sizeBytes: number;
  /** Set for simulated requests; see processing.ts. */
  dueAt?: number;
  fails?: boolean;
};

/** Set while simulated processing is running; see processing.ts. */
interface Processing {
  processingUntil?: number;
}

export type DocumentRecord = ResearchDocument & Processing;
/** Sample records have no fileKey because they never had a file. */
export type DatasetVersionRecord = DatasetVersion & Processing & { fileKey?: string };
export type RequirementRecord = MethodologyRequirement & { documentId: string };

export interface MockDatabase {
  projects: Project[];
  experiments: Experiment[];
  documents: DocumentRecord[];
  requirements: RequirementRecord[];
  datasets: Dataset[];
  datasetVersions: DatasetVersionRecord[];
  mappings: MappingRecord[];
  preparationLog: PreparationRecord[];
  researchSets: ResearchSetRecord[];
  runs: RunRecord[];
  reviews: ReviewRecord[];
  explanations: ExplanationRecord[];
  explanationFailures: ExplanationFailure[];
  reports: ReportRecord[];
  activity: Omit<ActivityEvent, "projectName">[];
}

/** Bump this whenever the record shapes or sample data change. */
const RECORDS_VERSION = 7;

export interface RecordStore {
  readDatabase: () => MockDatabase;
  writeDatabase: (next: MockDatabase) => MockDatabase;
  /** Forgets every record. The next read starts again from the initial records. */
  clearRecords: () => void;
}

/**
 * One set of records under its own key, starting from `createInitial`. `getStorage` runs on every
 * use, because browser storage does not exist while pages are built.
 */
export function createRecordStore(
  getStorage: () => Storage,
  keyPrefix: string,
  createInitial: () => MockDatabase,
): RecordStore {
  const storageKey = `${keyPrefix}${RECORDS_VERSION}`;
  let cache: MockDatabase | null = null;

  function readDatabase(): MockDatabase {
    const stored = cache ?? loadDatabase();
    const settled = settleProcessing(stored);
    return settled === stored ? stored : writeDatabase(settled);
  }

  function loadDatabase(): MockDatabase {
    const stored = getStorage().getItem(storageKey);
    if (stored) {
      try {
        cache = JSON.parse(stored) as MockDatabase;
        return cache;
      } catch {
        // Unreadable records are replaced below.
      }
    }
    clearRecords();
    return writeDatabase(createInitial());
  }

  function writeDatabase(next: MockDatabase): MockDatabase {
    getStorage().setItem(storageKey, JSON.stringify(next));
    cache = next;
    return next;
  }

  function clearRecords(): void {
    const storage = getStorage();
    for (const key of Object.keys(storage)) {
      if (key.startsWith(keyPrefix)) storage.removeItem(key);
    }
    cache = null;
  }

  return { readDatabase, writeDatabase, clearRecords };
}

export function createEmptyDatabase(): MockDatabase {
  return {
    projects: [],
    experiments: [],
    documents: [],
    requirements: [],
    datasets: [],
    datasetVersions: [],
    mappings: [],
    preparationLog: [],
    researchSets: [],
    runs: [],
    reviews: [],
    explanations: [],
    explanationFailures: [],
    reports: [],
    activity: [],
  };
}
