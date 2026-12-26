import type { Metadata } from "next";
import { ExplanationsScreen } from "@/components/explanations/explanations-screen";

export const metadata: Metadata = { title: "AI Explanations" };

export default async function ExplanationsPage({
  params,
}: PageProps<"/projects/[projectId]/explanations/[runId]">) {
  const { projectId, runId } = await params;
  return <ExplanationsScreen projectId={projectId} runId={runId} />;
}
