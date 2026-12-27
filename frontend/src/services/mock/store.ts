import { createEmptyDatabase, createRecordStore, type RecordStore } from "./database";
import { createFileStore, type FileStore } from "./file-store";
import { createNetwork, type Network } from "./network";

/**
 * SIMULATED BACKEND. Everything the simulated services read, write or wait for. Services are
 * created with one store and hold no other, so two sets can never touch each other's data.
 */
export interface MockStore extends RecordStore, FileStore, Network {}

/**
 * Stands in for the real application until FastAPI is connected. Shared by every tab. It starts
 * empty: only Demo Mode has sample data. Browsers that opened an earlier version may still hold
 * samples under `trusample.mock.`, which nothing reads any more.
 */
export const previewStore: MockStore = {
  ...createRecordStore(() => window.localStorage, "trusample.app.v", createEmptyDatabase),
  ...createFileStore("trusample.app.files"),
  ...createNetwork(),
};
