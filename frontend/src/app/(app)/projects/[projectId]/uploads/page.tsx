import type { Metadata } from "next";
import { UploadsScreen } from "@/components/uploads/uploads-screen";

export const metadata: Metadata = { title: "Data Upload" };

export default async function UploadsPage({
  params,
}: PageProps<"/projects/[projectId]/uploads">) {
  const { projectId } = await params;
  return <UploadsScreen projectId={projectId} />;
}
