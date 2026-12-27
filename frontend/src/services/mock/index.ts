import { type ExperimentInput, PROJECT_STATUSES, type ProjectInput } from "@/types";
import type { Services } from "../contracts";
import { ServiceError } from "../errors";
import { mockAuth } from "./auth";
import { createEmptyDatabase, readDatabase, writeDatabase } from "./database";
import { mockDatasets } from "./datasets";
import { mockDocuments } from "./documents";
import { mockExplanations } from "./explanations";
import { clearFiles } from "./file-store";
import { failExplanations, failReports, failRequests, simulateRequest } from "./network";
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
import { mockReports } from "./reports";
import { createSampleDatabase } from "./sample-data";
import { mockValidation } from "./validation";

/** SIMULATED BACKEND. Implements `Services` in the browser until FastAPI is connected. */

function cleanProject(input: ProjectInput): ProjectInput {
  if (!PROJECT_STATUSES.includes(input.status)) {
    throw new ServiceError("invalid", "Choose Active, Paused or Completed as the status.");
  }
  return { ...input, name: requireName(input.name), description: input.description.trim() };
}

export const mockServices: Services = {
  auth: mockAuth,

  dashboard: {
    getOverview: () =>
      simulateRequest(() => {
        const db = readDatabase();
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
    list: () => simulateRequest(() => selectProjectSummaries(readDatabase())),

    get: (projectId) => simulateRequest(() => requireProject(readDatabase(), projectId)),

    getOverview: (projectId) =>
      simulateRequest(() => {
        const db = readDatabase();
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
      simulateRequest(() => {
        const db = readDatabase();
        const now = new Date().toISOString();
        const project = {
          ...cleanProject(input),
          id: createId("prj"),
          createdAt: now,
          updatedAt: now,
        };
        const next = { ...db, projects: [...db.projects, project] };
        writeDatabase(withActivity(next, "project_created", project.id, project.name, now));
        return project;
      }),

    update: (projectId, input) =>
      simulateRequest(() => {
        const db = readDatabase();
        const now = new Date().toISOString();
        const project = {
          ...requireProject(db, projectId),
          ...cleanProject(input),
          updatedAt: now,
        };
        const projects = db.projects.map((item) => (item.id === projectId ? project : item));
        writeDatabase(
          withActivity({ ...db, projects }, "project_updated", projectId, project.name, now),
        );
        return project;
      }),

    listExperiments: (projectId) =>
      simulateRequest(() => {
        const db = readDatabase();
        requireProject(db, projectId);
        return db.experiments.filter((experiment) => experiment.projectId === projectId);
      }),

    addExperiment: (projectId, input: ExperimentInput) =>
      simulateRequest(() => {
        const db = readDatabase();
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
        writeDatabase(withActivity(next, "experiment_added", projectId, experiment.name, now));
        return experiment;
      }),
  },

  documents: mockDocuments,
  datasets: mockDatasets,
  validation: mockValidation,
  explanations: mockExplanations,
  reports: mockReports,

  activity: {
    list: ({ projectId, type, page, pageSize }) =>
      simulateRequest(() => {
        const events = selectActivity(readDatabase(), projectId).filter(
          (event) => !type || event.type === type,
        );
        const start = (page - 1) * pageSize;
        return { items: events.slice(start, start + pageSize), total: events.length };
      }),
  },
};

/** Used only by the "Sample data" dialog. Remove both when a real adapter is connected. */
export const mockControls = {
  async restoreSampleData() {
    await clearFiles();
    writeDatabase(createSampleDatabase());
  },
  async clearAllData() {
    await clearFiles();
    writeDatabase(createEmptyDatabase());
  },
  failRequests,
  failExplanations,
  failReports,
};
