import type { Metadata } from "next";
import { ReportsScreen } from "@/components/reports/reports-screen";

export const metadata: Metadata = { title: "Reports & History" };

export default async function ReportsPage({ params }: PageProps<"/projects/[projectId]/reports">) {
  const { projectId } = await params;
  return <ReportsScreen projectId={projectId} />;
}
