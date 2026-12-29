"use client";

import { ArrowRight, BookOpenText, FileClock, FileWarning, TableProperties } from "lucide-react";
import { useEffect } from "react";
import { useCurrentProject } from "@/components/layout/project-context";
import { StatusBadge } from "@/components/shared/badge";
import { Button, ButtonLink } from "@/components/shared/button";
import { Card, Section } from "@/components/shared/card";
import { DataGrid } from "@/components/shared/data-grid";
import { Select } from "@/components/shared/form";
import { MetadataList } from "@/components/shared/metadata-list";
import { PageHeader } from "@/components/shared/page-header";
import { StatStrip } from "@/components/shared/stat-strip";
import {
  EmptyState,
  ErrorState,
  LoadingRegion,
  Skeleton,
  StaleNotice,
} from "@/components/shared/states";
import { usePolling } from "@/hooks/use-polling";
import { parseOption, useQueryParams } from "@/hooks/use-query-params";
import { useResource } from "@/hooks/use-resource";
import { projectScreenHref, validationHref } from "@/navigation/routes";
import { ServiceError, services } from "@/services";
import type { DatasetOverview } from "@/types";
import { formatDateTime, pluralize } from "@/utils/format";
import { datasetStatusLabels } from "@/utils/labels";
import { ColumnMapping } from "./column-mapping";
import { ColumnProfile } from "./column-profile";
import { ReadinessCard } from "./readiness-card";
import { ResearchSetPanel } from "./research-set-panel";
import { TransformationLogPanel } from "./transformation-log-panel";
import { WorkingCopyPanel } from "./working-copy-panel";

interface DatasetScreenProps {
  projectId: string;
  datasetId: string;
}

export function DatasetScreen({ projectId, datasetId }: DatasetScreenProps) {
  const { project } = useCurrentProject();
  const [params, setParams] = useQueryParams();
  const requested = Number(params.get("version")) || null;
  const methodologyId = params.get("methodology");

  // Links normally name a version. Without one, the list tells us which is the latest.
  const versions = useResource(requested ? null : `datasets:${projectId}`, () =>
    services.datasets.list(projectId),
  );
  const latest = versions.data?.find((item) => item.datasetId === datasetId && item.isLatest);
  const version = requested ?? latest?.version ?? null;
  const overview = useResource(
    version === null
      ? null
      : `dataset:${projectId}:${datasetId}:${version}:${methodologyId ?? ""}`,
    () =>
      services.datasets.getOverview({
        projectId,
        datasetId,
        version: version ?? 0,
        methodologyId,
      }),
  );
  usePolling(overview.data?.dataset.status === "processing", overview.reload);

  const error =
    versions.data && !latest
      ? new ServiceError("not_found", "This dataset does not exist in this project.")
      : (versions.error ?? overview.error);

  if (error) {
    return (
      <>
        <PageHeader context={project.data?.name} title="Dataset Overview" />
        <ErrorState
          error={error}
          onRetry={() => {
            versions.reload();
            overview.reload();
          }}
          action={
            <ButtonLink href={projectScreenHref(projectId, "datasets")}>
              View all datasets
            </ButtonLink>
          }
        />
      </>
    );
  }
  if (!overview.data) {
    return (
      <>
        <PageHeader context={project.data?.name} title="Dataset Overview" />
        <LoadingRegion label="Loading dataset">
          <Skeleton className="h-24" />
          <div className="grid gap-8 xl:grid-cols-[minmax(0,1fr)_20rem]">
            <Skeleton className="h-96" />
            <Skeleton className="h-96" />
          </div>
        </LoadingRegion>
      </>
    );
  }
  return (
    <>
      <DatasetHeader
        overview={overview.data}
        projectName={project.data?.name}
        onVersionChange={(next) => setParams({ version: next, methodology: null, panel: null })}
      />
      <div className="space-y-6">
        {overview.stale && <StaleNotice onRetry={overview.reload} />}
        <DatasetContent
          overview={overview.data}
          onChange={overview.replace}
          onReload={overview.reload}
        />
      </div>
    </>
  );
}

function DatasetHeader({
  overview,
  projectName,
  onVersionChange,
}: {
  overview: DatasetOverview;
  projectName?: string;
  onVersionChange: (version: string) => void;
}) {
  const { dataset, description, projectId, versions } = overview;
  const status = datasetStatusLabels[dataset.status];
  const validation = validationHref(projectId, dataset.datasetId, dataset.version);
  const metadata = [
    { label: "File", value: dataset.filename },
    { label: "Experiment", value: dataset.experimentName },
    { label: "Uploaded", value: formatDateTime(dataset.uploadedAt) },
  ];
  return (
    <PageHeader
      context={projectName}
      title={dataset.name}
      description={description}
      status={<StatusBadge tone={status.tone}>{status.label}</StatusBadge>}
      actions={
        <>
          <Select
            aria-label="Dataset version"
            value={String(dataset.version)}
            onChange={(event) => onVersionChange(event.target.value)}
            options={versions.map((version, index) => ({
              value: String(version),
              label: index === 0 ? `Version ${version} (latest)` : `Version ${version}`,
            }))}
            className="w-44"
          />
          <ButtonLink variant="primary" href={validation}>
            Proceed to Validation
            <ArrowRight aria-hidden className="size-4" />
          </ButtonLink>
        </>
      }
    >
      <MetadataList items={metadata} />
    </PageHeader>
  );
}

const PANELS = ["working-copy", "log", "research"] as const;

function DatasetContent({
  overview,
  onChange,
  onReload,
}: {
  overview: DatasetOverview;
  onChange: (next: DatasetOverview) => void;
  onReload: () => void;
}) {
  const [params, setParams] = useQueryParams();
  const panel = parseOption(params.get("panel"), PANELS);
  const closePanel = () => setParams({ panel: null });
  const { projectId, dataset, inspection, log, researchSet } = overview;

  // The section a link points to does not exist until the dataset has loaded.
  useEffect(() => {
    const target = window.location.hash.slice(1);
    if (target) document.getElementById(target)?.scrollIntoView();
  }, []);

  return (
    <>
      {inspection && (
        <StatStrip
          label="Dataset summary"
          stats={[
            { label: "Rows", value: inspection.rowCount },
            { label: "Columns", value: inspection.columns.length },
            { label: "Missing values", value: inspection.missingValues },
            { label: "Duplicate rows", value: inspection.duplicateRows },
          ]}
        />
      )}
      <div className="grid items-start gap-8 xl:grid-cols-[minmax(0,1fr)_20rem]">
        <div className="min-w-0 space-y-8">
          {!inspection && <NotInspected overview={overview} onReload={onReload} />}
          {inspection && (
            <>
              <Section id="preview" title="Data preview">
                <DataGrid
                  caption="First rows of the dataset"
                  columns={inspection.columns.map((column) => column.name)}
                  rows={inspection.preview}
                />
                <p className="mt-2 text-[13px] text-muted">
                  First {inspection.preview.length} of {pluralize(inspection.rowCount, "row")},
                  read-only.
                </p>
              </Section>
              <ColumnProfile inspection={inspection} />
              <ColumnMapping
                overview={overview}
                onChange={onChange}
                onMethodologyChange={(documentId) => setParams({ methodology: documentId })}
              />
            </>
          )}
        </div>
        {/* Beside the content on wide screens, above it on narrow ones. */}
        <aside
          aria-label="Preparation"
          className="grid gap-6 max-xl:order-first md:grid-cols-2 xl:sticky xl:top-20 xl:grid-cols-1"
        >
          <ReadinessCard items={overview.readiness} />
          <Card className="space-y-2 self-start p-5">
            <h2 className="mb-3 text-base font-bold">Preparation records</h2>
            <Button
              className="w-full"
              disabled={!inspection}
              onClick={() => setParams({ panel: "working-copy" })}
            >
              <TableProperties aria-hidden className="size-4" />
              View Working Copy
            </Button>
            <Button className="w-full" onClick={() => setParams({ panel: "log" })}>
              <FileClock aria-hidden className="size-4" />
              View Transformation Log
            </Button>
            <Button className="w-full" onClick={() => setParams({ panel: "research" })}>
              <BookOpenText aria-hidden className="size-4" />
              {researchSet ? "Review Research Set" : "Prepare Research Set"}
            </Button>
          </Card>
        </aside>
      </div>

      {inspection && (
        <WorkingCopyPanel
          open={panel === "working-copy"}
          onClose={closePanel}
          projectId={projectId}
          dataset={dataset}
          inspection={inspection}
        />
      )}
      <TransformationLogPanel open={panel === "log"} onClose={closePanel} entries={log} />
      <ResearchSetPanel
        open={panel === "research"}
        onClose={closePanel}
        overview={overview}
        onChange={onChange}
      />
    </>
  );
}

function NotInspected({
  overview,
  onReload,
}: {
  overview: DatasetOverview;
  onReload: () => void;
}) {
  if (overview.dataset.status === "processing") {
    return (
      <LoadingRegion label="Processing dataset">
        <p className="text-muted">This dataset is being processed. Its contents appear here soon.</p>
        <Skeleton className="h-80" />
      </LoadingRegion>
    );
  }
  if (overview.dataset.status === "processed") {
    // It was inspected before, so uploading it again is not the first thing to try.
    return (
      <EmptyState
        icon={FileWarning}
        title="The data is not available at the moment"
        description={overview.inspectionError ?? "Try again in a moment."}
        action={<Button onClick={onReload}>Try again</Button>}
      />
    );
  }
  return (
    <EmptyState
      icon={FileWarning}
      title="This file could not be inspected"
      description={overview.inspectionError ?? "Processing failed, so there is nothing to show."}
      action={
        <ButtonLink
          href={projectScreenHref(overview.projectId, "uploads")}
        >
          Go to Data Upload
        </ButtonLink>
      }
    />
  );
}
