import type { Metadata } from "next";
import { RunIndexScreen } from "@/components/runs/run-index-screen";

export const metadata: Metadata = { title: "Validation Results" };

export default async function ResultsIndexPage({
  params,
}: PageProps<"/projects/[projectId]/results">) {
  const { projectId } = await params;
  return <RunIndexScreen projectId={projectId} screen="results" />;
}
