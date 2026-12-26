import type { Metadata } from "next";
import { DatasetIndexScreen } from "@/components/datasets/dataset-index-screen";

export const metadata: Metadata = { title: "Dataset Overview" };

export default async function DatasetsPage({
  params,
}: PageProps<"/projects/[projectId]/datasets">) {
  const { projectId } = await params;
  return <DatasetIndexScreen projectId={projectId} />;
}
