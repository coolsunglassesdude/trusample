import { includesExplanations, type ReportDetails, type ReportSummary } from "@/types";
import type { ReportService } from "../contracts";
import { ServiceError } from "../errors";
import type { MockDatabase, ReportRecord } from "./database";
import { selectExplanations } from "./explanations";
import { requireProject } from "./queries";
import { renderReport, writeReport } from "./report-content";
import type { MockStore } from "./store";

/**
 * SIMULATED BACKEND. Reports are written when requested and become available a moment later; see
 * processing.ts. The PDF is built again from the saved content on every download.
 */
const REPORT_MS = 2500;

function toSummary(record: ReportRecord): ReportSummary {
  const { id, projectId, name, type, version, runId, dataset, methodology } = record;
  const { status, requestedAt, completedAt, failureReason, sizeBytes } = record;
  return {
    id,
    projectId,
    name,
    type,
    version,
    runId,
    dataset,
    methodology,
    status,
    requestedAt,
    completedAt,
    failureReason,
    sizeBytes: status === "ready" ? sizeBytes : null,
  };
}

function toDetails(record: ReportRecord): ReportDetails {
  const { summary, sections } = record;
  const ready = record.status === "ready";
  return { ...toSummary(record), summary: ready ? summary : "", sections: ready ? sections : [] };
}

function requireReport(db: MockDatabase, projectId: string, reportId: string): ReportRecord {
  const report = db.reports.find((item) => item.id === reportId && item.projectId === projectId);
  if (!report) throw new ServiceError("not_found", "This report does not exist.");
  return report;
}

export const createReports = (store: MockStore): ReportService => ({
  list: (projectId) =>
    store.simulateRequest(() => {
      const db = store.readDatabase();
      requireProject(db, projectId);
      return db.reports
        .filter((item) => item.projectId === projectId)
        .sort((a, b) => b.requestedAt.localeCompare(a.requestedAt))
        .map(toSummary);
    }),

  get: (projectId, reportId) =>
    store.simulateRequest(() =>
      toDetails(requireReport(store.readDatabase(), projectId, reportId)),
    ),

  generate: (projectId, runId, type) =>
    store.simulateRequest(() => {
      const db = store.readDatabase();
      const { run, explanations } = selectExplanations(db, projectId, runId);
      if (run.status !== "completed") {
        throw new ServiceError("invalid", "Reports are available once a run completes.");
      }
      if (includesExplanations(type) && !explanations.some((item) => item.versions.length > 0)) {
        throw new ServiceError("invalid", "This run has no AI explanations to include.");
      }
      const earlier = db.reports.filter((item) => item.runId === runId && item.type === type);
      if (earlier.some((item) => item.status === "generating")) {
        throw new ServiceError("invalid", "This report is already being generated.");
      }
      const highest = Math.max(0, ...db.reports.map((item) => Number(item.id.replace("RP-", ""))));
      const request = {
        id: `RP-${String(highest + 1).padStart(4, "0")}`,
        type,
        version: Math.max(0, ...earlier.map((item) => item.version)) + 1,
        runId,
        requestedAt: new Date().toISOString(),
      };
      const report: ReportRecord = {
        ...request,
        ...writeReport(db, projectId, request, explanations),
        status: "generating",
        completedAt: null,
        failureReason: null,
        dueAt: Date.now() + REPORT_MS,
        fails: store.shouldFail("reports"),
      };
      store.writeDatabase({ ...db, reports: [...db.reports, report] });
      return toSummary(report);
    }),

  download: (projectId, reportId) =>
    store.simulateRequest(() => {
      const report = requireReport(store.readDatabase(), projectId, reportId);
      if (report.status !== "ready") {
        throw new ServiceError("invalid", "This report is not ready to download.");
      }
      return {
        filename: `${report.runId}-${report.type}-report-v${report.version}.pdf`,
        content: renderReport(report),
      };
    }),
});
