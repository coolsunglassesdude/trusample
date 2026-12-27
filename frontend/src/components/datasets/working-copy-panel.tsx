"use client";

import { useState } from "react";
import { DataGrid } from "@/components/shared/data-grid";
import { DetailPanel } from "@/components/shared/dialog";
import { Pagination } from "@/components/shared/pagination";
import { ErrorState, LoadingRegion, Skeleton, StaleNotice } from "@/components/shared/states";
import { useResource } from "@/hooks/use-resource";
import { services } from "@/services";
import type { DatasetInspection, DatasetVersionSummary } from "@/types";
import { pluralize } from "@/utils/format";

const PAGE_SIZE = 20;

interface WorkingCopyPanelProps {
  open: boolean;
  onClose: () => void;
  projectId: string;
  dataset: DatasetVersionSummary;
  inspection: DatasetInspection;
}

export function WorkingCopyPanel({
  open,
  onClose,
  projectId,
  dataset,
  inspection,
}: WorkingCopyPanelProps) {
  return (
    <DetailPanel
      open={open}
      onClose={onClose}
      wide
      title="Working Copy"
      description={
        <p className="text-muted">
          A separate, read-only copy of {dataset.filename} v{dataset.version}, used for inspection
          and validation. No values were changed, and the original stays as you uploaded it.
        </p>
      }
    >
      <WorkingCopyRows projectId={projectId} dataset={dataset} inspection={inspection} />
    </DetailPanel>
  );
}

/** Mounted only while the panel is open, so rows load on demand. */
function WorkingCopyRows({
  projectId,
  dataset,
  inspection,
}: Pick<WorkingCopyPanelProps, "projectId" | "dataset" | "inspection">) {
  const { datasetId, version } = dataset;
  const [page, setPage] = useState(1);
  const rows = useResource(`rows:${projectId}:${datasetId}:${version}:${page}`, () =>
    services.datasets.listRows(projectId, datasetId, version, { page, pageSize: PAGE_SIZE }),
  );
  return (
    <div className="space-y-4">
      <p className="font-semibold">
        {pluralize(inspection.rowCount, "row")}, {pluralize(inspection.columns.length, "column")}
      </p>
      {rows.status === "loading" && (
        <LoadingRegion label="Loading rows">
          <Skeleton className="h-[42rem]" />
        </LoadingRegion>
      )}
      {rows.error && <ErrorState error={rows.error} onRetry={rows.reload} />}
      {rows.stale && <StaleNotice onRetry={rows.reload} />}
      {rows.data && (
        <DataGrid
          caption="Working copy rows"
          columns={inspection.columns.map((column) => column.name)}
          rows={rows.data.items}
          firstRow={(page - 1) * PAGE_SIZE + 1}
        />
      )}
      <Pagination
        page={page}
        pageSize={PAGE_SIZE}
        total={inspection.rowCount}
        onChange={setPage}
      />
    </div>
  );
}
