"use client";

import { useParams } from "next/navigation";
import { createContext, type ReactNode, useContext, useMemo } from "react";
import { type Resource, useResource } from "@/hooks/use-resource";
import { services } from "@/services";
import type { Project } from "@/types";

interface ProjectContextValue {
  /** Taken from the URL, so it survives refresh and shared links. Null outside a project. */
  projectId: string | null;
  project: Resource<Project>;
}

const ProjectContext = createContext<ProjectContextValue | null>(null);

/** Loads the current project once for the sidebar, breadcrumbs and screens to share. */
export function ProjectProvider({ children }: { children: ReactNode }) {
  const params = useParams<{ projectId?: string }>();
  const projectId = params.projectId ?? null;
  const project = useResource(projectId && `project:${projectId}`, () =>
    services.projects.get(projectId ?? ""),
  );
  const value = useMemo(() => ({ projectId, project }), [projectId, project]);
  return <ProjectContext value={value}>{children}</ProjectContext>;
}

export function useCurrentProject(): ProjectContextValue {
  const value = useContext(ProjectContext);
  if (!value) throw new Error("useCurrentProject must be used inside ProjectProvider");
  return value;
}
