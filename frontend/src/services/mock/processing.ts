import type { DatasetVersionRecord, DocumentRecord, MockDatabase } from "./database";

/**
 * SIMULATED BACKEND. Uploaded files stay in "processing" for a moment, then settle.
 * Nothing is read from the file, so no requirements are ever invented for it.
 */
const PROCESSING_MS = 3000;

export function processingDeadline(): number {
  return Date.now() + PROCESSING_MS;
}

/** Returns the same object when nothing has finished. */
export function settleProcessing(db: MockDatabase): MockDatabase {
  const now = Date.now();
  const isDue = (item: DocumentRecord | DatasetVersionRecord) =>
    item.status === "processing" && (item.processingUntil ?? 0) <= now;
  if (!db.documents.some(isDue) && !db.datasetVersions.some(isDue)) return db;

  return {
    ...db,
    documents: db.documents.map((item) =>
      isDue(item)
        ? {
            ...item,
            status: item.category === "methodology" ? "needs_review" : "processed",
            processingUntil: undefined,
          }
        : item,
    ),
    datasetVersions: db.datasetVersions.map((item) =>
      isDue(item) ? { ...item, status: "processed", processingUntil: undefined } : item,
    ),
  };
}
