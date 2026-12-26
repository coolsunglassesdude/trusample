"use client";

import { ShieldCheck } from "lucide-react";
import { useCurrentProject } from "@/components/layout/project-context";
import { ButtonLink } from "@/components/shared/button";
import { PageHeader } from "@/components/shared/page-header";
import {
  EmptyState,
  ErrorState,
  LoadingRegion,
  Skeleton,
  StaleNotice,
} from "@/components/shared/states";
import { RunTable } from "@/components/validation/run-table";
import { usePolling } from "@/hooks/use-polling";
import { useResource } from "@/hooks/use-resource";
import { projectScreenHref, routes } from "@/navigation/routes";
import { services } from "@/services";

const screens = {
  results: {
    title: "Validation Results",
    description: "Choose a run to see what Python found and record your review.",
  },
  explanations: {
    title: "AI Explanations",
    description:
      "Choose a completed run. Nothing is sent to Claude until you ask for explanations there.",
  },
};

interface RunIndexScreenProps {
  projectId: string;
  screen: keyof typeof screens;
}

/** Where "Validation Results" and "AI Explanations" lead when no run has been chosen yet. */
export function RunIndexScreen({ projectId, screen }: RunIndexScreenProps) {
  const { project } = useCurrentProject();
  const runs = useResource(`runs:${projectId}`, () => services.validation.listRuns(projectId));
  usePolling(
    runs.data?.some((run) => run.status === "running" || run.status === "queued") ?? false,
    runs.reload,
  );
  const visible = runs.data?.filter((run) => screen === "results" || run.status === "completed");

  return (
    <>
      <PageHeader context={project.data?.name} {...screens[screen]} />
      {runs.error && (
        <ErrorState
          error={runs.error}
          onRetry={runs.reload}
          action={<ButtonLink href={routes.projects}>View All Projects</ButtonLink>}
        />
      )}
      {runs.status === "loading" && (
        <LoadingRegion label="Loading validation runs">
          <Skeleton className="h-64" />
        </LoadingRegion>
      )}
      {visible && (
        <div className="space-y-4">
          {runs.stale && <StaleNotice onRetry={runs.reload} />}
          {visible.length === 0 ? (
            <EmptyState
              icon={ShieldCheck}
              title={screen === "results" ? "No validation runs yet" : "No completed runs yet"}
              description="Run a validation first. Its findings appear here when it completes."
              action={
                <ButtonLink
                  variant="primary"
                  href={projectScreenHref(projectId, "validation") ?? routes.project(projectId)}
                >
                  Go to Validation
                </ButtonLink>
              }
            />
          ) : (
            <RunTable caption="Validation runs in this project" runs={visible} screen={screen} />
          )}
        </div>
      )}
    </>
  );
}
