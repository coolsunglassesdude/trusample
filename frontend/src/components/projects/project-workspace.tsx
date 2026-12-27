"use client";

import { FlaskConical, Pencil, ShieldCheck } from "lucide-react";
import Link from "next/link";
import { useState } from "react";
import { ActivityList } from "@/components/activity/activity-list";
import { useCurrentProject } from "@/components/layout/project-context";
import { StatusBadge } from "@/components/shared/badge";
import { Button, ButtonLink } from "@/components/shared/button";
import { Section } from "@/components/shared/card";
import { PageHeader } from "@/components/shared/page-header";
import { StatStrip } from "@/components/shared/stat-strip";
import { EmptyState, ErrorState, LoadingRegion, Skeleton } from "@/components/shared/states";
import { useToast } from "@/components/shared/toast";
import { RunTable } from "@/components/validation/run-table";
import { useResource } from "@/hooks/use-resource";
import { routes } from "@/navigation/routes";
import { type ProjectOverview, services } from "@/services";
import type { Project } from "@/types";
import { formatDate, formatRelative } from "@/utils/format";
import { projectStatusLabels } from "@/utils/labels";
import { AddExperimentButton } from "./add-experiment-button";
import { DeleteProjectButton } from "./delete-project-dialog";
import { DataUploadCard, ProjectBrainCard } from "./entry-cards";
import { ExperimentCard } from "./experiment-card";
import { ProjectFormDialog } from "./project-form-dialog";

export function ProjectWorkspace({ projectId }: { projectId: string }) {
  const { project } = useCurrentProject();
  const overview = useResource(`project-overview:${projectId}`, () =>
    services.projects.getOverview(projectId),
  );

  function reloadAll() {
    project.reload();
    overview.reload();
  }

  const error = project.error ?? overview.error;
  if (error) {
    return (
      <ErrorState
        error={error}
        onRetry={reloadAll}
        action={<ButtonLink href={routes.projects}>View All Projects</ButtonLink>}
      />
    );
  }

  if (!project.data || !overview.data) {
    return (
      <LoadingRegion label="Loading project">
        <Skeleton className="h-20 max-w-2xl" />
        <Skeleton className="h-24" />
        <div className="grid gap-6 xl:grid-cols-[minmax(0,1fr)_20rem]">
          <Skeleton className="h-96" />
          <Skeleton className="h-96" />
        </div>
      </LoadingRegion>
    );
  }

  return (
    <>
      <ProjectHeader project={project.data} overview={overview.data} onSaved={reloadAll} />
      <WorkspaceContent projectId={projectId} overview={overview.data} onChanged={reloadAll} />
    </>
  );
}

function ProjectHeader({
  project,
  overview,
  onSaved,
}: {
  project: Project;
  overview: ProjectOverview;
  onSaved: () => void;
}) {
  const [editing, setEditing] = useState(false);
  const showToast = useToast();
  const status = projectStatusLabels[project.status];
  const metadata = [
    { label: "Category", value: project.category },
    { label: "Created", value: formatDate(project.createdAt) },
    { label: "Last updated", value: formatRelative(project.updatedAt) },
  ];
  return (
    <>
      <PageHeader
        title={project.name}
        description={project.description || "No description yet."}
        status={<StatusBadge tone={status.tone}>{status.label}</StatusBadge>}
        actions={
          <>
            <Button onClick={() => setEditing(true)}>
              <Pencil aria-hidden className="size-4" />
              Edit Project
            </Button>
            <DeleteProjectButton project={project} overview={overview} />
          </>
        }
      >
        <dl className="mt-3 flex flex-wrap gap-x-6 gap-y-1 text-[13px]">
          {metadata.map((item) => (
            <div key={item.label} className="flex gap-1.5">
              <dt className="text-muted">{item.label}</dt>
              <dd className="font-semibold">{item.value}</dd>
            </div>
          ))}
        </dl>
      </PageHeader>
      <ProjectFormDialog
        open={editing}
        onClose={() => setEditing(false)}
        project={project}
        onSaved={() => {
          setEditing(false);
          showToast("Project updated");
          onSaved();
        }}
      />
    </>
  );
}

function WorkspaceContent({
  projectId,
  overview,
  onChanged,
}: {
  projectId: string;
  overview: ProjectOverview;
  onChanged: () => void;
}) {
  const { statistics, experiments, brain, recentUploads, recentRuns, recentActivity } = overview;
  return (
    <div className="space-y-8">
      <StatStrip
        label="Project statistics"
        stats={[
          { label: "Experiments", value: statistics.experiments },
          { label: "Datasets", value: statistics.datasets },
          { label: "Validation runs", value: statistics.validationRuns },
          { label: "Open findings", value: statistics.openFindings, hint: "From latest runs" },
        ]}
      />
      <div className="grid items-start gap-8 xl:grid-cols-[minmax(0,1fr)_20rem]">
        <div className="space-y-8">
          <Section
            id="experiments"
            title="Experiments"
            action={<AddExperimentButton projectId={projectId} onAdded={onChanged} />}
          >
            {experiments.length === 0 ? (
              <EmptyState
                icon={FlaskConical}
                title="No experiments yet"
                description="Add an experiment first. Datasets and methodology are linked to it."
              />
            ) : (
              <ul className="grid gap-4 md:grid-cols-2">
                {experiments.map((experiment) => (
                  <li key={experiment.id} className="min-w-0">
                    <ExperimentCard experiment={experiment} />
                  </li>
                ))}
              </ul>
            )}
          </Section>
          <Section id="validation-activity" title="Recent validation activity">
            {recentRuns.length === 0 ? (
              <EmptyState
                icon={ShieldCheck}
                title="No validation runs yet"
                description="Runs appear here after you validate a dataset."
              />
            ) : (
              <RunTable runs={recentRuns} />
            )}
          </Section>
        </div>
        <div className="grid items-start gap-6 md:grid-cols-2 xl:grid-cols-1">
          <ProjectBrainCard projectId={projectId} brain={brain} />
          <DataUploadCard
            projectId={projectId}
            datasetCount={statistics.datasets}
            uploads={recentUploads}
          />
          <Section
            id="project-activity"
            title="Recent project activity"
            action={
              <Link
                href={routes.projectActivity(projectId)}
                className="text-[13px] font-semibold text-brand hover:underline"
              >
                View all
              </Link>
            }
          >
            <ActivityList events={recentActivity} />
          </Section>
        </div>
      </div>
    </div>
  );
}
