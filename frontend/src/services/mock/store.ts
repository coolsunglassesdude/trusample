import { createRecordStore, type RecordStore } from "./database";
import { createFileStore, type FileStore } from "./file-store";
import { createNetwork, type FailureKind, type Network } from "./network";

/**
 * SIMULATED BACKEND. Everything the simulated services read, write or wait for. Services are
 * created with one store and hold no other, so two sets can never touch each other's data.
 */
export interface MockStore extends RecordStore, FileStore, Network {}

function createSwitch(key: string) {
  return {
    get: () => window.localStorage.getItem(key) === "1",
    set: (on: boolean) => {
      if (on) window.localStorage.setItem(key, "1");
      else window.localStorage.removeItem(key);
    },
  };
}

/** Test controls of the "Sample data" dialog. They affect the preview store and nothing else. */
export const failureSwitches: Record<FailureKind, ReturnType<typeof createSwitch>> = {
  requests: createSwitch("trusample.mock.failRequests"),
  explanations: createSwitch("trusample.mock.failExplanations"),
  reports: createSwitch("trusample.mock.failReports"),
};

/** Stands in for the real application until FastAPI is connected. Shared by every tab. */
export const previewStore: MockStore = {
  ...createRecordStore(() => window.localStorage, "trusample.mock.v"),
  ...createFileStore("trusample.mock.files"),
  ...createNetwork((kind) => failureSwitches[kind].get()),
};
