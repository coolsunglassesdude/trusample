import { createMockServices } from "../mock";
import { createRecordStore } from "../mock/database";
import { createFileStore, deleteFileRange } from "../mock/file-store";
import { createNetwork } from "../mock/network";
import { createSampleDatabase } from "../mock/sample-data";
import type { MockStore } from "../mock/store";
import {
  closeDemoSession,
  openDemoSession,
  readDemoSession,
  requireDemoSession,
} from "./session";

/**
 * The public demo: the simulated services on a store of their own. They hold no reference to the
 * application's services or storage, so nothing done in the demo can reach a real account.
 */
const FILES = "trusample.demo.files";
const DAY_MS = 24 * 60 * 60 * 1000;

const store: MockStore = {
  ...createRecordStore(
    () => {
      requireDemoSession();
      return window.sessionStorage;
    },
    "trusample.demo.v",
    createSampleDatabase,
  ),
  ...createFileStore(FILES, () => `${requireDemoSession()}:`),
  ...createNetwork(),
};

export const demoServices = createMockServices(store);

/** A tab that was closed without leaving the demo could not delete the files added in it. */
async function deleteAbandonedFiles(): Promise<void> {
  await deleteFileRange(FILES, IDBKeyRange.upperBound(String(Date.now() - DAY_MS)));
}

export const demoMode = {
  isActive: () => readDemoSession() !== null,

  /** Names the demo this tab is in. Starting and resetting give it a new name; exit removes it. */
  session: readDemoSession,

  /** Continues the demo of this tab, or starts one with untouched sample data. */
  async start(): Promise<void> {
    if (demoMode.isActive()) return;
    openDemoSession();
    store.clearRecords();
    // Neither starting nor leaving waits for files, which most visitors never add.
    deleteAbandonedFiles().catch(() => undefined);
  },

  /** Back to untouched sample data, which the next read writes again. */
  async reset(): Promise<void> {
    await store.clearFiles();
    store.clearRecords();
    openDemoSession();
  },

  /** Removes everything the demo stored. Does nothing outside the demo. */
  exit(): void {
    if (!demoMode.isActive()) return;
    store.clearFiles().catch(() => undefined);
    store.clearRecords();
    closeDemoSession();
  },
};
