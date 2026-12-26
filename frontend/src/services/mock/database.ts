import type {
  ActivityEvent,
  Dataset,
  DatasetVersion,
  Experiment,
  FindingCounts,
  MethodologyRequirement,
  Project,
  ResearchDocument,
  RunStatus,
} from "@/types";
import { settleProcessing } from "./processing";
import { createSampleDatabase } from "./sample-data";

/** SIMULATED BACKEND. Records live in this browser's localStorage and nowhere else. */

export interface RunRecord {
  id: string;
  projectId: string;
  experimentId: string;
  datasetId: string;
  datasetVersion: number;
  methodologyId: string | null;
  status: RunStatus;
  startedAt: string;
  findingCounts: FindingCounts | null;
  openFindings: number;
}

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
  runs: RunRecord[];
  activity: Omit<ActivityEvent, "projectName">[];
}

/** Bump the suffix whenever the record shapes or sample data change. */
const KEY_PREFIX = "trusample.mock.v";
const STORAGE_KEY = `${KEY_PREFIX}3`;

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
    runs: [],
    activity: [],
  };
}
