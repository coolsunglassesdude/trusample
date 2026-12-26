import type { Dataset, DatasetFormat } from "@/types";
import type { DatasetService, DatasetTarget } from "../contracts";
import { ServiceError } from "../errors";
import { type MockDatabase, readDatabase, writeDatabase } from "./database";
import { getOriginalFile, putFile } from "./file-store";
import { simulateRequest, simulateTransfer } from "./network";
import { processingDeadline } from "./processing";
import { requireProject, selectDatasetVersions } from "./queries";
import { createId, requireName, withActivity } from "./records";

/** SIMULATED BACKEND. Dataset registration and versions. */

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
    return getOriginalFile(record.fileKey ?? "", record.filename);
  },
};
