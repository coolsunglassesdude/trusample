import type { Metadata } from "next";
import { BrainScreen } from "@/components/project-brain/brain-screen";

export const metadata: Metadata = { title: "Project Brain" };

export default async function BrainPage({ params }: PageProps<"/projects/[projectId]/brain">) {
  const { projectId } = await params;
  return <BrainScreen projectId={projectId} />;
}
