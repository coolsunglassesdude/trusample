import type { ActivityType, ExperimentInput, ProjectInput } from "@/types";
import type { Services } from "../contracts";
import { ServiceError } from "../errors";
import { createEmptyDatabase, readDatabase, writeDatabase } from "./database";
import type { MockDatabase } from "./database";
import { getFailRequests, setFailRequests, simulateRequest } from "./network";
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
import { createSampleDatabase } from "./sample-data";

/** SIMULATED BACKEND. Implements `Services` in the browser until FastAPI is connected. */

function createId(prefix: string): string {
  return `${prefix}-${crypto.randomUUID().slice(0, 8)}`;
}

function requireName(name: string): string {
  const trimmed = name.trim();
  if (!trimmed) throw new ServiceError("invalid", "Enter a name.");
  return trimmed;
}

function withActivity(
  db: MockDatabase,
  type: ActivityType,
  projectId: string,
  subject: string,
  occurredAt: string,
): MockDatabase {
  const event = { id: createId("act"), type, projectId, subject, occurredAt };
  return { ...db, activity: [event, ...db.activity] };
}

function cleanProject(input: ProjectInput): ProjectInput {
  return { ...input, name: requireName(input.name), description: input.description.trim() };
}

export const mockServices: Services = {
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
  restoreSampleData: () => writeDatabase(createSampleDatabase()),
  clearAllData: () => writeDatabase(createEmptyDatabase()),
  getFailRequests,
  setFailRequests,
};
