import type {
  ActivityEvent,
  Dataset,
  DatasetVersion,
  Experiment,
  FindingCounts,
  Project,
  ResearchDocument,
  RunStatus,
} from "@/types";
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

export interface MockDatabase {
  projects: Project[];
  experiments: Experiment[];
  documents: ResearchDocument[];
  datasets: Dataset[];
  datasetVersions: DatasetVersion[];
  runs: RunRecord[];
  activity: Omit<ActivityEvent, "projectName">[];
}

/** Bump the suffix whenever the record shapes or sample data change. */
const STORAGE_KEY = "trusample.mock.v1";

let cache: MockDatabase | null = null;

export function readDatabase(): MockDatabase {
  if (cache) return cache;
  const stored = window.localStorage.getItem(STORAGE_KEY);
  if (stored) {
    try {
      cache = JSON.parse(stored) as MockDatabase;
      return cache;
    } catch {
      // Unreadable sample data is replaced below.
    }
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
    datasets: [],
    datasetVersions: [],
    runs: [],
    activity: [],
  };
}
