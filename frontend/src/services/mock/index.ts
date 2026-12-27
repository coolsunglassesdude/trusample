import { type ExperimentInput, PROJECT_STATUSES, type ProjectInput } from "@/types";
import type { Services } from "../contracts";
import { ServiceError } from "../errors";
import { mockAuth } from "./auth";
import type { MockDatabase } from "./database";
import { createDatasets } from "./datasets";
import { createDocuments } from "./documents";
import { createExplanations } from "./explanations";
import { findingId } from "./progress";
import {
  requireProject,
  selectActivity,
  selectBrain,
  selectExperiments,
  selectProjectSummaries,
  selectRuns,
  selectStatistics,
  selectUploads,
} from "./queries";
import { createId, requireName, withActivity } from "./records";
import { createReports } from "./reports";
import type { MockStore } from "./store";
import { createValidation } from "./validation";

/** SIMULATED BACKEND. Implements `Services` in the browser, for Demo Mode only. */

function cleanProject(input: ProjectInput): ProjectInput {
  if (!PROJECT_STATUSES.includes(input.status)) {
    throw new ServiceError("invalid", "Choose Active, Paused or Completed as the status.");
  }
  return { ...input, name: requireName(input.name), description: input.description.trim() };
}

/** Every record outside a project, and the keys of the files that belonged to it. */
function withoutProject(db: MockDatabase, projectId: string) {
  const isOther = (item: { projectId: string }) => item.projectId !== projectId;
  const idsOf = (items: { id: string; projectId: string }[]) =>
    new Set(items.filter((item) => !isOther(item)).map((item) => item.id));
  const documents = idsOf(db.documents);
  const datasets = idsOf(db.datasets);
  const runs = idsOf(db.runs);
  const findings = new Set(
    db.runs.filter((run) => !isOther(run)).flatMap((run) =>
      run.findings.map((_, index) => findingId(run, index)),
    ),
  );
  const isOtherDataset = (item: { datasetId: string }) => !datasets.has(item.datasetId);
  const isOtherFinding = (item: { findingId: string }) => !findings.has(item.findingId);

  const next: MockDatabase = {
    projects: db.projects.filter((project) => project.id !== projectId),
    experiments: db.experiments.filter(isOther),
    documents: db.documents.filter(isOther),
    requirements: db.requirements.filter((item) => !documents.has(item.documentId)),
    datasets: db.datasets.filter(isOther),
    datasetVersions: db.datasetVersions.filter(isOtherDataset),
    mappings: db.mappings.filter(isOtherDataset),
    preparationLog: db.preparationLog.filter(isOtherDataset),
    researchSets: db.researchSets.filter(isOtherDataset),
    runs: db.runs.filter(isOther),
    reviews: db.reviews.filter(isOtherFinding),
    explanations: db.explanations.filter((item) => !runs.has(item.runId)),
    explanationFailures: db.explanationFailures.filter(isOtherFinding),
    reports: db.reports.filter(isOther),
    activity: db.activity.filter(isOther),
  };
  const versions = db.datasetVersions.filter((version) => !isOtherDataset(version));
  const fileKeys = [...documents, ...versions.flatMap(({ fileKey }) => fileKey ?? [])];
  return { next, fileKeys };
}

type WorkspaceServices = Pick<Services, "dashboard" | "projects" | "activity">;

const createWorkspace = (store: MockStore): WorkspaceServices => ({
  dashboard: {
    getOverview: () =>
      store.simulateRequest(() => {
        const db = store.readDatabase();
        const statistics = selectStatistics(db);
        return {
          statistics: {
            projects: db.projects.length,
            datasets: statistics.datasets,
            validationRuns: statistics.validationRuns,
            issuesRequiringReview: statistics.openFindings,
          },
          recentProjects: selectProjectSummaries(db).slice(0, 4),
          recentActivity: selectActivity(db).slice(0, 8),
          recentRuns: selectRuns(db).slice(0, 5),
        };
      }),
  },

  projects: {
    list: () => store.simulateRequest(() => selectProjectSummaries(store.readDatabase())),

    get: (projectId) =>
      store.simulateRequest(() => requireProject(store.readDatabase(), projectId)),

    getOverview: (projectId) =>
      store.simulateRequest(() => {
        const db = store.readDatabase();
        requireProject(db, projectId);
        return {
          statistics: selectStatistics(db, projectId),
          experiments: selectExperiments(db, projectId),
          brain: selectBrain(db, projectId),
          recentUploads: selectUploads(db, projectId).slice(0, 3),
          recentRuns: selectRuns(db, projectId).slice(0, 5),
          recentActivity: selectActivity(db, projectId).slice(0, 6),
        };
      }),

    create: (input) =>
      store.simulateRequest(() => {
        const db = store.readDatabase();
        const now = new Date().toISOString();
        const project = {
          ...cleanProject(input),
          id: createId("prj"),
          createdAt: now,
          updatedAt: now,
        };
        const next = { ...db, projects: [...db.projects, project] };
        store.writeDatabase(withActivity(next, "project_created", project.id, project.name, now));
        return project;
      }),

    update: (projectId, input) =>
      store.simulateRequest(() => {
        const db = store.readDatabase();
        const now = new Date().toISOString();
        const project = {
          ...requireProject(db, projectId),
          ...cleanProject(input),
          updatedAt: now,
        };
        const projects = db.projects.map((item) => (item.id === projectId ? project : item));
        store.writeDatabase(
          withActivity({ ...db, projects }, "project_updated", projectId, project.name, now),
        );
        return project;
      }),

    async remove(projectId) {
      const files = await store.simulateRequest(() => {
        const db = store.readDatabase();
        requireProject(db, projectId);
        const { next, fileKeys } = withoutProject(db, projectId);
        store.writeDatabase(next);
        return fileKeys;
      });
      await Promise.all(files.map(store.deleteFile));
    },

    listExperiments: (projectId) =>
      store.simulateRequest(() => {
        const db = store.readDatabase();
        requireProject(db, projectId);
        return db.experiments.filter((experiment) => experiment.projectId === projectId);
      }),

    addExperiment: (projectId, input: ExperimentInput) =>
      store.simulateRequest(() => {
        const db = store.readDatabase();
        requireProject(db, projectId);
        const now = new Date().toISOString();
        const experiment = {
          id: createId("exp"),
          projectId,
          name: requireName(input.name),
          description: input.description.trim(),
          createdAt: now,
        };
        const next = {
          ...db,
          experiments: [...db.experiments, experiment],
          projects: db.projects.map((item) =>
            item.id === projectId ? { ...item, updatedAt: now } : item,
          ),
        };
        store.writeDatabase(
          withActivity(next, "experiment_added", projectId, experiment.name, now),
        );
        return experiment;
      }),
  },

  activity: {
    list: ({ projectId, type, page, pageSize }) =>
      store.simulateRequest(() => {
        const events = selectActivity(store.readDatabase(), projectId).filter(
          (event) => !type || event.type === type,
        );
        const start = (page - 1) * pageSize;
        return { items: events.slice(start, start + pageSize), total: events.length };
      }),
  },
});

/** The simulated services on one store. They reach no other records or files. */
export function createMockServices(store: MockStore): Services {
  return {
    auth: mockAuth,
    ...createWorkspace(store),
    documents: createDocuments(store),
    datasets: createDatasets(store),
    validation: createValidation(store),
    explanations: createExplanations(store),
    reports: createReports(store),
  };
}
