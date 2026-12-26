import type { Metadata } from "next";
import { ValidationScreen } from "@/components/validation/validation-screen";

export const metadata: Metadata = { title: "Validation" };

export default async function ValidationPage({
  params,
}: PageProps<"/projects/[projectId]/validation">) {
  const { projectId } = await params;
  return <ValidationScreen projectId={projectId} />;
}
