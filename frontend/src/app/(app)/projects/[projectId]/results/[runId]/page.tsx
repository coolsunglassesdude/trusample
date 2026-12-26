import type { Metadata } from "next";
import { ResultsScreen } from "@/components/results/results-screen";

export const metadata: Metadata = { title: "Validation Results" };

export default async function ResultsPage({
  params,
}: PageProps<"/projects/[projectId]/results/[runId]">) {
  const { projectId, runId } = await params;
  return <ResultsScreen projectId={projectId} runId={runId} />;
}
