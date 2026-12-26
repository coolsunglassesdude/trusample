"use client";

import { Database } from "lucide-react";
import Link from "next/link";
import { useCurrentProject } from "@/components/layout/project-context";
import { StatusBadge } from "@/components/shared/badge";
import { ButtonLink } from "@/components/shared/button";
import { type Column, DataTable } from "@/components/shared/data-table";
import { PageHeader } from "@/components/shared/page-header";
import {
  EmptyState,
  ErrorState,
  LoadingRegion,
  Skeleton,
  StaleNotice,
} from "@/components/shared/states";
import { usePolling } from "@/hooks/use-polling";
import { useResource } from "@/hooks/use-resource";
import { datasetHref, projectScreenHref, routes } from "@/navigation/routes";
import { services } from "@/services";
import type { DatasetVersionSummary } from "@/types";
import { formatRelative } from "@/utils/format";
import { datasetStatusLabels } from "@/utils/labels";

/** Where "Dataset Overview" leads when no dataset has been chosen yet. */
export function DatasetIndexScreen({ projectId }: { projectId: string }) {
  const { project } = useCurrentProject();
  const versions = useResource(`datasets:${projectId}`, () => services.datasets.list(projectId));
  usePolling(
    versions.data?.some((version) => version.status === "processing") ?? false,
    versions.reload,
  );
  const latest = versions.data?.filter((version) => version.isLatest);

  const columns: Column<DatasetVersionSummary>[] = [
    {
      id: "dataset",
      header: "Dataset",
      cell: (version) => (
        <div className="min-w-36">
          <Link
            href={datasetHref(projectId, version.datasetId, version.version) ?? "#"}
            className="font-bold hover:text-brand hover:underline"
          >
            {version.name}
          </Link>
          <p className="text-[13px] break-all text-muted">{version.filename}</p>
        </div>
      ),
    },
    {
      id: "experiment",
      header: "Experiment",
      hideBelow: "md",
      cell: (version) => version.experimentName,
    },
    {
      id: "version",
      header: "Latest version",
      cell: (version) => <span className="font-semibold">v{version.version}</span>,
    },
    {
      id: "uploaded",
      header: "Uploaded",
      hideBelow: "sm",
      cell: (version) => (
        <span className="whitespace-nowrap text-muted">{formatRelative(version.uploadedAt)}</span>
      ),
    },
    {
      id: "status",
      header: "Processing",
      cell: (version) => {
        const status = datasetStatusLabels[version.status];
        return <StatusBadge tone={status.tone}>{status.label}</StatusBadge>;
      },
    },
  ];

  return (
    <>
      <PageHeader
        context={project.data?.name}
        title="Dataset Overview"
        description="Choose a dataset to inspect it and prepare it for validation."
      />
      {versions.error && (
        <ErrorState
          error={versions.error}
          onRetry={versions.reload}
          action={<ButtonLink href={routes.projects}>View All Projects</ButtonLink>}
        />
      )}
      {versions.status === "loading" && (
        <LoadingRegion label="Loading datasets">
          <Skeleton className="h-64" />
        </LoadingRegion>
      )}
      {latest && (
        <div className="space-y-4">
          {versions.stale && <StaleNotice onRetry={versions.reload} />}
          {latest.length === 0 ? (
            <EmptyState
              icon={Database}
              title="No datasets yet"
              description="Upload a CSV or Excel file to inspect it here."
              action={
                <ButtonLink
                  variant="primary"
                  href={projectScreenHref(projectId, "uploads") ?? routes.project(projectId)}
                >
                  Upload Dataset
                </ButtonLink>
              }
            />
          ) : (
            <DataTable
              caption="Datasets in this project"
              columns={columns}
              rows={latest}
              rowKey={(version) => version.datasetId}
            />
          )}
        </div>
      )}
    </>
  );
}
