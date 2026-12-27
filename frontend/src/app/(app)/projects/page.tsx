import type { Metadata } from "next";
import { Suspense } from "react";
import { ProjectsScreen } from "@/components/projects/projects-screen";

export const metadata: Metadata = { title: "All Projects" };

export default function ProjectsPage() {
  // Filters are read from the URL, which is only known in the browser.
  return (
    <Suspense>
      <ProjectsScreen />
    </Suspense>
  );
}
