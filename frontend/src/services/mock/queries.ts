import type {
  ActivityEvent,
  ExperimentSummary,
  MethodologyRef,
  Project,
  ProjectBrainStatus,
  ProjectBrainSummary,
  ProjectStatistics,
  ProjectSummary,
  RecentUpload,
  ResearchDocument,
  ValidationRunSummary,
} from "@/types";
import { ServiceError } from "../errors";
import type { MockDatabase, RunRecord } from "./database";

/** SIMULATED BACKEND. Every count is computed from stored records, never typed in. */

function byNewest<T>(date: (item: T) => string) {
  return (a: T, b: T) => date(b).localeCompare(date(a));
}

export function requireProject(db: MockDatabase, projectId: string): Project {
  const project = db.projects.find((item) => item.id === projectId);
  if (!project) throw new ServiceError("not_found", "This project does not exist.");
  return project;
}

export function selectActivity(db: MockDatabase, projectId?: string): ActivityEvent[] {
  const names = new Map(db.projects.map((project) => [project.id, project.name]));
  return db.activity
    .filter((event) => !projectId || event.projectId === projectId)
    .map((event) => ({ ...event, projectName: names.get(event.projectId) ?? "Unknown project" }))
    .sort(byNewest((event) => event.occurredAt));
}

export function selectRuns(db: MockDatabase, projectId?: string): ValidationRunSummary[] {
  return db.runs
    .filter((run) => !projectId || run.projectId === projectId)
    .sort(byNewest((run) => run.startedAt))
    .map((run) => ({
      id: run.id,
      projectId: run.projectId,
      projectName: requireProject(db, run.projectId).name,
      experimentId: run.experimentId,
      dataset: {
        datasetId: run.datasetId,
        name: db.datasets.find((item) => item.id === run.datasetId)?.name ?? "Unknown dataset",
        version: run.datasetVersion,
      },
      methodology: toMethodologyRef(db.documents.find((item) => item.id === run.methodologyId)),
      status: run.status,
      startedAt: run.startedAt,
      findingCounts: run.findingCounts,
    }));
}

function toMethodologyRef(document: ResearchDocument | undefined): MethodologyRef | null {
  if (!document) return null;
  return {
    documentId: document.id,
    filename: document.filename,
    version: document.version,
    verified: document.verified === true,
  };
}

/** A newer completed run supersedes older ones, so each dataset counts once. */
function countOpenFindings(runs: RunRecord[]): number {
  const latest = new Map<string, RunRecord>();
  for (const run of runs) {
    if (run.status !== "completed") continue;
    const current = latest.get(run.datasetId);
    if (!current || run.startedAt > current.startedAt) latest.set(run.datasetId, run);
  }
  return [...latest.values()].reduce((total, run) => total + run.openFindings, 0);
}

export function selectStatistics(db: MockDatabase, projectId?: string): ProjectStatistics {
  const inScope = (item: { projectId: string }) => !projectId || item.projectId === projectId;
  const runs = db.runs.filter(inScope);
  return {
    experiments: db.experiments.filter(inScope).length,
    datasets: db.datasets.filter(inScope).length,
    validationRuns: runs.length,
    openFindings: countOpenFindings(runs),
  };
}

export function selectProjectSummaries(db: MockDatabase): ProjectSummary[] {
  return db.projects
    .map((project) => {
      const statistics = selectStatistics(db, project.id);
      return {
        ...project,
        experimentCount: statistics.experiments,
        datasetCount: statistics.datasets,
        lastActivityAt: selectActivity(db, project.id)[0]?.occurredAt ?? project.updatedAt,
      };
    })
    .sort(byNewest((project) => project.lastActivityAt));
}

export function selectExperiments(db: MockDatabase, projectId: string): ExperimentSummary[] {
  return db.experiments
    .filter((experiment) => experiment.projectId === projectId)
    .map((experiment) => {
      const methodology = db.documents
        .filter((item) => item.category === "methodology" && item.experimentId === experiment.id)
        .sort(byNewest((item) => item.uploadedAt))[0];
      const latestRun = db.runs
        .filter((run) => run.experimentId === experiment.id)
        .sort(byNewest((run) => run.startedAt))[0];
      return {
        ...experiment,
        methodology: toMethodologyRef(methodology),
        datasetCount: db.datasets.filter((item) => item.experimentId === experiment.id).length,
        latestRunStatus: latestRun?.status ?? null,
      };
    });
}

export function selectBrain(db: MockDatabase, projectId: string): ProjectBrainSummary {
  const documents = db.documents.filter((document) => document.projectId === projectId);
  let status: ProjectBrainStatus = "ready";
  if (documents.length === 0) status = "empty";
  else if (documents.some((item) => item.status === "needs_review" || item.status === "failed"))
    status = "needs_review";
  else if (documents.some((item) => item.status === "processing")) status = "processing";

  const methodologyDocuments = documents.filter((item) => item.category === "methodology").length;
  return {
    status,
    totalDocuments: documents.length,
    methodologyDocuments,
    contextDocuments: documents.length - methodologyDocuments,
  };
}

export function selectUploads(db: MockDatabase, projectId: string): RecentUpload[] {
  const datasets = new Map(
    db.datasets.filter((item) => item.projectId === projectId).map((item) => [item.id, item]),
  );
  return db.datasetVersions
    .flatMap((version) => {
      const dataset = datasets.get(version.datasetId);
      if (!dataset) return [];
      return [
        {
          datasetId: dataset.id,
          name: dataset.name,
          version: version.version,
          filename: version.filename,
          uploadedAt: version.uploadedAt,
        },
      ];
    })
    .sort(byNewest((upload) => upload.uploadedAt));
}
