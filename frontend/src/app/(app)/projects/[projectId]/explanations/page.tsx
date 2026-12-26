import type { Metadata } from "next";
import { RunIndexScreen } from "@/components/runs/run-index-screen";

export const metadata: Metadata = { title: "AI Explanations" };

export default async function ExplanationsIndexPage({
  params,
}: PageProps<"/projects/[projectId]/explanations">) {
  const { projectId } = await params;
  return <RunIndexScreen projectId={projectId} screen="explanations" />;
}
