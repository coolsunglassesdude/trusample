"use client";

import { ArrowLeft, ArrowRight, Sparkles } from "lucide-react";
import { Button, ButtonLink } from "@/components/shared/button";
import { DataGrid } from "@/components/shared/data-grid";
import { DetailPanel } from "@/components/shared/dialog";
import { SeverityBadge } from "@/components/shared/severity";
import { ErrorState, LoadingRegion, Skeleton } from "@/components/shared/states";
import { useResource } from "@/hooks/use-resource";
import { runHref } from "@/navigation/routes";
import { services } from "@/services";
import type { Finding, RunResults } from "@/types";
import { pluralize } from "@/utils/format";
import { checkLabels, engineLabels } from "@/utils/labels";
import { FindingFacts } from "./finding-facts";
import { ReviewControl } from "./review-control";

interface FindingPanelProps {
  projectId: string;
  finding: Finding | undefined;
  /** Neighbours in the filtered table, for reviewing one finding after another. */
  previousId: string | undefined;
  nextId: string | undefined;
  onOpen: (findingId: string) => void;
  onClose: () => void;
  onChange: (results: RunResults) => void;
}

export function FindingPanel({
  projectId,
  finding,
  previousId,
  nextId,
  onOpen,
  onClose,
  onChange,
}: FindingPanelProps) {
  const explanation = finding && runHref(projectId, "explanations", finding.runId, finding.id);
  return (
    <DetailPanel
      open={finding !== undefined}
      onClose={onClose}
      wide
      title={finding?.title ?? ""}
      description={
        finding && (
          <div className="flex flex-wrap items-center gap-x-3 gap-y-1">
            <SeverityBadge severity={finding.severity} />
            <span className="text-muted">
              {engineLabels[finding.engine]}, {checkLabels[finding.check]}
            </span>
          </div>
        )
      }
      footer={
        <div className="flex flex-wrap justify-between gap-2">
          <div className="flex gap-2">
            <Button size="sm" disabled={!previousId} onClick={() => previousId && onOpen(previousId)}>
              <ArrowLeft aria-hidden className="size-4" />
              Previous
            </Button>
            <Button size="sm" disabled={!nextId} onClick={() => nextId && onOpen(nextId)}>
              Next
              <ArrowRight aria-hidden className="size-4" />
            </Button>
          </div>
          {explanation && (
            <ButtonLink size="sm" href={explanation}>
              <Sparkles aria-hidden className="size-4" />
              Open AI Explanation
            </ButtonLink>
          )}
        </div>
      }
    >
      {finding && (
        // A new finding starts with a clean review control and its own rows.
        <div key={finding.id} className="space-y-6">
          <p>{finding.description}</p>
          <FindingFacts projectId={projectId} finding={finding} />
          <AffectedRows projectId={projectId} finding={finding} />
          <ReviewControl projectId={projectId} finding={finding} onChange={onChange} />
        </div>
      )}
    </DetailPanel>
  );
}

function AffectedRows({ projectId, finding }: { projectId: string; finding: Finding }) {
  const { id, rows, column } = finding;
  const affected = useResource(rows.length > 0 ? `affected:${projectId}:${id}` : null, () =>
    services.validation.getAffectedRows(projectId, id),
  );
  return (
    <section aria-labelledby="affected-rows">
      <h3 id="affected-rows" className="font-bold">
        Affected rows
      </h3>
      {rows.length === 0 ? (
        <p className="mt-0.5 text-muted">This finding does not point to specific rows.</p>
      ) : (
        <div className="mt-2 space-y-2">
          {affected.status === "loading" && (
            <LoadingRegion label="Loading affected rows">
              <Skeleton className="h-28" />
            </LoadingRegion>
          )}
          {affected.error && <ErrorState error={affected.error} onRetry={affected.reload} />}
          {affected.data && (
            <DataGrid
              caption="Affected rows"
              columns={affected.data.columns}
              rows={affected.data.rows.map((row) => row.values)}
              rowNumbers={affected.data.rows.map((row) => row.number)}
              highlight={column}
            />
          )}
          <p className="text-[13px] text-muted">
            {affected.data && affected.data.rows.length < rows.length
              ? `The first ${affected.data.rows.length.toLocaleString("en")} of `
              : ""}
            {pluralize(rows.length, "row")} from the working copy, shown as recorded.
          </p>
        </div>
      )}
    </section>
  );
}
