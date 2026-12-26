import type { Dataset, DatasetFormat } from "@/types";
import type { DatasetSelection, DatasetService, DatasetTarget } from "../contracts";
import { ServiceError } from "../errors";
import { type MappingRecord, type MockDatabase, readDatabase, writeDatabase } from "./database";
import { getOriginalFile, putFile } from "./file-store";
import { simulateRequest, simulateTransfer } from "./network";
import { buildOverview, loadWorkingCopy, requireVersion, type WorkingCopy } from "./preparation";
import { processingDeadline } from "./processing";
import { requireProject, selectDatasetVersions } from "./queries";
import { createId, requireName, withActivity } from "./records";
import { retrievePassages } from "./sample-passages";
import { createSampleTable } from "./sample-tables";
import { toCsv } from "./table";

/** SIMULATED BACKEND. Dataset registration, versions and preparation. */

function toFormat(filename: string): DatasetFormat {
  const extension = filename.split(".").pop()?.toLowerCase();
  if (extension === "csv" || extension === "xlsx") return extension;
  throw new ServiceError("invalid", "Only CSV and XLSX files can be registered.");
}

function resolveDataset(db: MockDatabase, projectId: string, target: DatasetTarget): Dataset {
  const datasets = db.datasets.filter((item) => item.projectId === projectId);
  if (target.kind === "version") {
    const dataset = datasets.find((item) => item.id === target.datasetId);
    if (!dataset) throw new ServiceError("not_found", "This dataset does not exist.");
    return dataset;
  }
  const name = requireName(target.name);
  if (datasets.some((item) => item.name.toLowerCase() === name.toLowerCase())) {
    throw new ServiceError("invalid", `A dataset named "${name}" already exists.`);
  }
  if (!db.experiments.some((item) => item.id === target.experimentId)) {
    throw new ServiceError("invalid", "Choose an experiment.");
  }
  return {
    id: createId("ds"),
    projectId,
    experimentId: target.experimentId,
    name,
    description: target.description.trim(),
  };
}

async function readCopy({ datasetId, version }: DatasetSelection): Promise<WorkingCopy | null> {
  const record = await simulateRequest(() => requireVersion(readDatabase(), datasetId, version));
  return record.status === "processed" ? loadWorkingCopy(record) : null;
}

type MappingChoice = Pick<MappingRecord, "column" | "variable">;

/** Saves decisions with a log entry each. The dataset itself is not touched. */
function saveMappings(
  db: MockDatabase,
  { datasetId, version }: DatasetSelection,
  methodologyId: string,
  choices: MappingChoice[],
): MockDatabase {
  const now = new Date().toISOString();
  const changed = new Set(choices.map((choice) => choice.column));
  const kept = db.mappings.filter(
    (item) =>
      item.datasetId !== datasetId ||
      item.version !== version ||
      item.methodologyId !== methodologyId ||
      !changed.has(item.column),
  );
  return writeDatabase({
    ...db,
    mappings: [
      ...kept,
      ...choices.map((choice) => ({ ...choice, datasetId, version, methodologyId })),
    ],
    preparationLog: [
      ...db.preparationLog,
      ...choices.map(({ column, variable }) => ({
        id: createId("log"),
        datasetId,
        version,
        kind: "researcher" as const,
        description: variable
          ? `Confirmed that ${column} is ${variable}`
          : `Left ${column} unmapped`,
        occurredAt: now,
      })),
    ],
  });
}

export const mockDatasets: DatasetService = {
  list: (projectId) =>
    simulateRequest(() => {
      const db = readDatabase();
      requireProject(db, projectId);
      return selectDatasetVersions(db, projectId);
    }),

  async register({ projectId, target, file }, onProgress) {
    const format = toFormat(file.name);
    await simulateTransfer(onProgress);
    // Store the file before reading records, so nothing changes between read and write.
    const fileKey = createId("file");
    await putFile(fileKey, file);

    const db = readDatabase();
    requireProject(db, projectId);
    const dataset = resolveDataset(db, projectId, target);
    const versions = db.datasetVersions.filter((item) => item.datasetId === dataset.id);
    const version = Math.max(0, ...versions.map((item) => item.version)) + 1;
    const now = new Date().toISOString();
    const next: MockDatabase = {
      ...db,
      datasets: target.kind === "new" ? [...db.datasets, dataset] : db.datasets,
      datasetVersions: [
        ...db.datasetVersions,
        {
          datasetId: dataset.id,
          version,
          filename: file.name,
          format,
          sizeBytes: file.size,
          uploadedAt: now,
          status: "processing",
          processingUntil: processingDeadline(),
          fileKey,
        },
      ],
    };
    writeDatabase(
      withActivity(next, "dataset_registered", projectId, `${dataset.name} v${version}`, now),
    );
    return { datasetId: dataset.id, name: dataset.name, version };
  },

  async downloadOriginal(datasetId, version) {
    const record = await simulateRequest(() => {
      const found = readDatabase().datasetVersions.find(
        (item) => item.datasetId === datasetId && item.version === version,
      );
      if (!found) throw new ServiceError("not_found", "This dataset version does not exist.");
      return found;
    });
    const sample = createSampleTable(datasetId, version);
    if (sample && record.format === "csv") {
      const content = new Blob([toCsv(sample)], { type: "text/csv" });
      return { filename: `sample-${record.filename}`, content };
    }
    return getOriginalFile(record.fileKey ?? "", record.filename);
  },

  async getOverview(selection) {
    const copy = await readCopy(selection);
    return buildOverview(readDatabase(), selection, copy);
  },

  async listRows(datasetId, version, { page, pageSize }) {
    const copy = await readCopy({ datasetId, version, methodologyId: null });
    if (!copy?.table) {
      throw new ServiceError("invalid", copy?.error ?? "This dataset is still being processed.");
    }
    const { rows } = copy.table;
    const start = (page - 1) * pageSize;
    return { items: rows.slice(start, start + pageSize), total: rows.length };
  },

  async setMapping(selection, column, variable) {
    const copy = await readCopy(selection);
    const db = readDatabase();
    const { methodology, mappings, variables } = buildOverview(db, selection, copy);
    if (!methodology || !mappings.some((item) => item.column === column)) {
      throw new ServiceError("invalid", "This column cannot be mapped.");
    }
    if (variable && !variables.includes(variable)) {
      throw new ServiceError("invalid", "The methodology does not name this variable.");
    }
    const other = mappings.find(
      (item) =>
        variable && item.variable === variable && item.status === "confirmed" && item.column !== column,
    );
    if (other) {
      throw new ServiceError("invalid", `${variable} is already mapped to ${other.column}.`);
    }
    const next = saveMappings(db, selection, methodology.documentId, [{ column, variable }]);
    return buildOverview(next, selection, copy);
  },

  async confirmSuggestedMappings(selection) {
    const copy = await readCopy(selection);
    const db = readDatabase();
    const { methodology, mappings } = buildOverview(db, selection, copy);
    const suggested = mappings.filter((item) => item.status === "suggested");
    if (!methodology || suggested.length === 0) {
      throw new ServiceError("invalid", "There are no suggested mappings to confirm.");
    }
    const next = saveMappings(
      db,
      selection,
      methodology.documentId,
      suggested.map(({ column, variable }) => ({ column, variable })),
    );
    return buildOverview(next, selection, copy);
  },

  async prepareResearchSet(selection) {
    const copy = await readCopy(selection);
    const db = readDatabase();
    const { projectId, dataset } = buildOverview(db, selection, copy);
    const { datasetId, version } = selection;
    const now = new Date().toISOString();
    const passages = retrievePassages(
      db.documents,
      projectId,
      dataset.experimentId,
      copy?.table?.columns ?? [],
    );
    const next = writeDatabase({
      ...db,
      researchSets: [
        ...db.researchSets.filter(
          (item) => item.datasetId !== datasetId || item.version !== version,
        ),
        { datasetId, version, preparedAt: now, passages },
      ],
      preparationLog: [
        ...db.preparationLog,
        {
          id: createId("log"),
          datasetId,
          version,
          kind: "researcher",
          description: "Prepared the Research Set",
          occurredAt: now,
        },
      ],
    });
    return buildOverview(next, selection, copy);
  },
};
