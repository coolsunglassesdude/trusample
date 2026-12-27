import type {
  DatasetVersionRecord,
  DocumentRecord,
  MockDatabase,
  ReportRecord,
  RunRecord,
} from "./database";
import { runDeadline } from "./progress";
import { withActivity } from "./records";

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
  const isFinished = (run: RunRecord) => run.status === "running" && runDeadline(run) <= now;
  const isWritten = (report: ReportRecord) =>
    report.status === "generating" && (report.dueAt ?? 0) <= now;
  const finished = db.runs.filter(isFinished);
  const written = db.reports.filter(isWritten);
  if (
    !db.documents.some(isDue) &&
    !db.datasetVersions.some(isDue) &&
    finished.length === 0 &&
    written.length === 0
  ) {
    return db;
  }

  const next: MockDatabase = {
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
    runs: db.runs.map((run) =>
      isFinished(run)
        ? { ...run, status: "completed", completedAt: new Date(runDeadline(run)).toISOString() }
        : run,
    ),
    reports: db.reports.map((report): ReportRecord => {
      if (!isWritten(report)) return report;
      if (report.fails) {
        return { ...report, status: "failed", failureReason: "The PDF could not be created." };
      }
      const completedAt = new Date(report.dueAt ?? now).toISOString();
      return { ...report, status: "ready", completedAt };
    }),
  };
  const logged = written
    .filter((report) => !report.fails)
    .reduce(
      (current, report) =>
        withActivity(
          current,
          "report_generated",
          report.projectId,
          `${report.name} (${report.id})`,
          new Date(report.dueAt ?? now).toISOString(),
        ),
      next,
    );
  return finished.reduce(
    (current, run) =>
      withActivity(
        current,
        "validation_completed",
        run.projectId,
        run.id,
        new Date(runDeadline(run)).toISOString(),
      ),
    logged,
  );
}
