import type { Metadata } from "next";
import { DatasetScreen } from "@/components/datasets/dataset-screen";

export const metadata: Metadata = { title: "Dataset Overview" };

export default async function DatasetPage({
  params,
}: PageProps<"/projects/[projectId]/datasets/[datasetId]">) {
  const { projectId, datasetId } = await params;
  return <DatasetScreen projectId={projectId} datasetId={decodeURIComponent(datasetId)} />;
}
