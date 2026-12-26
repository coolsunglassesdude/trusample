export type DatasetFormat = "csv" | "xlsx";

export interface Dataset {
  id: string;
  projectId: string;
  experimentId: string;
  name: string;
}

/** Every upload is a new version. Existing versions are never replaced. */
export interface DatasetVersion {
  datasetId: string;
  version: number;
  filename: string;
  format: DatasetFormat;
  uploadedAt: string;
}

/** An exact dataset version, as shown next to runs and uploads. */
export interface DatasetVersionRef {
  datasetId: string;
  name: string;
  version: number;
}

export interface RecentUpload extends DatasetVersionRef {
  filename: string;
  uploadedAt: string;
}
