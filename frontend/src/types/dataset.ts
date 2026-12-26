export type DatasetFormat = "csv" | "xlsx";

export type DatasetStatus = "processing" | "processed" | "failed";

export interface Dataset {
  id: string;
  projectId: string;
  experimentId: string;
  name: string;
  description: string;
}

/** Every upload is a new version. Existing versions are never replaced. */
export interface DatasetVersion {
  datasetId: string;
  version: number;
  filename: string;
  format: DatasetFormat;
  sizeBytes: number;
  uploadedAt: string;
  status: DatasetStatus;
}

export interface DatasetVersionSummary extends DatasetVersion {
  name: string;
  experimentId: string;
  experimentName: string;
  isLatest: boolean;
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
