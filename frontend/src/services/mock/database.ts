import type {
  ActivityEvent,
  Dataset,
  DatasetVersion,
  Experiment,
  MethodologyRequirement,
  PreparationKind,
  Project,
  ResearchDocument,
  ResearchSet,
  RunStatus,
  ValidationCheck,
  ValidationRunDetails,
  ValidationType,
} from "@/types";
import { settleProcessing } from "./processing";
import { createSampleDatabase } from "./sample-data";
import type { FindingRecord } from "./sample-findings";

/** SIMULATED BACKEND. Records live in this browser's localStorage and nowhere else. */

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
  /** Kept back until the run completes. */
  findings: FindingRecord[];
  /** How many findings the researcher has already dealt with. */
  reviewedFindings: number;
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
  activity: Omit<ActivityEvent, "projectName">[];
}

/** Bump the suffix whenever the record shapes or sample data change. */
const KEY_PREFIX = "trusample.mock.v";
const STORAGE_KEY = `${KEY_PREFIX}5`;

let cache: MockDatabase | null = null;

export function readDatabase(): MockDatabase {
  const stored = cache ?? loadDatabase();
  const settled = settleProcessing(stored);
  return settled === stored ? stored : writeDatabase(settled);
}

function loadDatabase(): MockDatabase {
  const stored = window.localStorage.getItem(STORAGE_KEY);
  if (stored) {
    try {
      cache = JSON.parse(stored) as MockDatabase;
      return cache;
    } catch {
      // Unreadable sample data is replaced below.
    }
  }
  for (const key of Object.keys(window.localStorage)) {
    if (key.startsWith(KEY_PREFIX)) window.localStorage.removeItem(key);
  }
  return writeDatabase(createSampleDatabase());
}

export function writeDatabase(next: MockDatabase): MockDatabase {
  window.localStorage.setItem(STORAGE_KEY, JSON.stringify(next));
  cache = next;
  return next;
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
    activity: [],
  };
}
