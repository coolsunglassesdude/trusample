import { type ExperimentInput, PROJECT_STATUSES, type ProjectInput } from "@/types";
import type { Services } from "../contracts";
import { ServiceError } from "../errors";
import { mockAuth } from "./auth";
import { createEmptyDatabase } from "./database";
import { createDatasets } from "./datasets";
import { createDocuments } from "./documents";
import { createExplanations } from "./explanations";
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
import { createSampleDatabase } from "./sample-data";
import { failureSwitches, type MockStore, previewStore } from "./store";
import { createValidation } from "./validation";

/** SIMULATED BACKEND. Implements `Services` in the browser until FastAPI is connected. */

function cleanProject(input: ProjectInput): ProjectInput {
  if (!PROJECT_STATUSES.includes(input.status)) {
    throw new ServiceError("invalid", "Choose Active, Paused or Completed as the status.");
  }
  return { ...input, name: requireName(input.name), description: input.description.trim() };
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

export const mockServices = createMockServices(previewStore);

/** Used only by the "Sample data" dialog. Remove both when a real adapter is connected. */
export const mockControls = {
  async restoreSampleData() {
    await previewStore.clearFiles();
    previewStore.writeDatabase(createSampleDatabase());
  },
  async clearAllData() {
    await previewStore.clearFiles();
    previewStore.writeDatabase(createEmptyDatabase());
  },
  failRequests: failureSwitches.requests,
  failExplanations: failureSwitches.explanations,
  failReports: failureSwitches.reports,
};
