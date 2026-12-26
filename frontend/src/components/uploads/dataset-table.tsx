"use client";

import { Database, Download, FilePlus2, SearchX } from "lucide-react";
import Link from "next/link";
import { useState } from "react";
import { StatusBadge } from "@/components/shared/badge";
import { Button, IconButton } from "@/components/shared/button";
import { Section } from "@/components/shared/card";
import { type Column, DataTable } from "@/components/shared/data-table";
import { SearchInput, Select } from "@/components/shared/form";
import { EmptyState, InlineError } from "@/components/shared/states";
import { useQueryParams } from "@/hooks/use-query-params";
import { useSubmission } from "@/hooks/use-submission";
import { projectScreenHref } from "@/navigation/routes";
import { services } from "@/services";
import type { DatasetVersionSummary, Experiment } from "@/types";
import { saveFile } from "@/utils/files";
import { formatBytes, formatRelative } from "@/utils/format";
import { datasetStatusLabels } from "@/utils/labels";

interface DatasetTableProps {
  projectId: string;
  versions: DatasetVersionSummary[];
  experiments: Experiment[];
  onUploadVersion: (datasetId: string) => void;
}

/** One row per version, so earlier versions are never hidden or replaced. */
export function DatasetTable({
  projectId,
  versions,
  experiments,
  onUploadVersion,
}: DatasetTableProps) {
  const [params, setParams] = useQueryParams();
  // URL updates arrive in a transition, so the field keeps its own copy while typing.
  const [search, setSearch] = useState(params.get("q") ?? "");
  const experimentId = params.get("experiment");
  const download = useSubmission();

  const term = search.trim().toLowerCase();
  const visible = versions.filter(
    (version) =>
      (!term || `${version.name} ${version.filename}`.toLowerCase().includes(term)) &&
      (!experimentId || version.experimentId === experimentId),
  );

  const columns: Column<DatasetVersionSummary>[] = [
    {
      id: "dataset",
      header: "Dataset",
      cell: (version) => <DatasetName projectId={projectId} version={version} />,
    },
    {
      id: "experiment",
      header: "Experiment",
      hideBelow: "lg",
      cell: (version) => version.experimentName,
    },
    {
      id: "version",
      header: "Version",
      cell: (version) => (
        <span className="whitespace-nowrap">
          <span className="font-semibold">v{version.version}</span>
          {version.isLatest && version.version > 1 && (
            <span className="text-muted"> latest</span>
          )}
        </span>
      ),
    },
    {
      id: "format",
      header: "Format",
      hideBelow: "md",
      cell: (version) => version.format.toUpperCase(),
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
      header: "Status",
      hideBelow: "sm",
      cell: (version) => {
        const status = datasetStatusLabels[version.status];
        return <StatusBadge tone={status.tone}>{status.label}</StatusBadge>;
      },
    },
    {
      id: "actions",
      header: "Actions",
      align: "right",
      cell: (version) => (
        <div className="flex justify-end">
          {version.isLatest && (
            <IconButton
              label={`Upload a new version of ${version.name}`}
              onClick={() => onUploadVersion(version.datasetId)}
            >
              <FilePlus2 aria-hidden className="size-4" />
            </IconButton>
          )}
          <IconButton
            label={`Download original of ${version.name} v${version.version}`}
            disabled={download.saving}
            onClick={() =>
              download.submit(
                () => services.datasets.downloadOriginal(version.datasetId, version.version),
                (original) => saveFile(original.filename, original.content),
              )
            }
          >
            <Download aria-hidden className="size-4" />
          </IconButton>
        </div>
      ),
    },
  ];

  return (
    <Section id="registered-datasets" title="Uploaded datasets">
      {versions.length === 0 ? (
        <EmptyState
          icon={Database}
          title="No datasets yet"
          description="Datasets you upload are listed here with every version."
        />
      ) : (
        <div className="space-y-4">
          <div className="flex flex-col gap-3 sm:flex-row">
            <SearchInput
              label="Search datasets"
              placeholder="Search by name or filename"
              value={search}
              onChange={(value) => {
                setSearch(value);
                setParams({ q: value.trim() || null });
              }}
              className="flex-1 sm:max-w-sm"
            />
            <Select
              aria-label="Filter by experiment"
              value={experimentId ?? ""}
              onChange={(event) => setParams({ experiment: event.target.value || null })}
              options={[
                { value: "", label: "All experiments" },
                ...experiments.map((item) => ({ value: item.id, label: item.name })),
              ]}
              className="sm:w-64"
            />
          </div>
          {download.failure && <InlineError>{download.failure}</InlineError>}
          {visible.length === 0 ? (
            <EmptyState
              icon={SearchX}
              title="No matching datasets"
              description="No dataset matches this search and filter."
              action={
                <Button
                  onClick={() => {
                    setSearch("");
                    setParams({ q: null, experiment: null });
                  }}
                >
                  Clear filters
                </Button>
              }
            />
          ) : (
            <DataTable
              caption="Uploaded dataset versions"
              columns={columns}
              rows={visible}
              rowKey={(version) => `${version.datasetId}-${version.version}`}
            />
          )}
        </div>
      )}
    </Section>
  );
}

function DatasetName({
  projectId,
  version,
}: {
  projectId: string;
  version: DatasetVersionSummary;
}) {
  const href = projectScreenHref(projectId, "datasets", version.datasetId);
  return (
    <div className="min-w-36">
      {href ? (
        <Link
          href={`${href}?version=${version.version}`}
          className="font-bold hover:text-brand hover:underline"
        >
          {version.name}
        </Link>
      ) : (
        <span className="font-bold">{version.name}</span>
      )}
      <p className="text-[13px] break-all text-muted">
        {version.filename}, {formatBytes(version.sizeBytes)}
      </p>
    </div>
  );
}
