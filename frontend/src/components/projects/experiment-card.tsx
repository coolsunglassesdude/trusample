import { ShieldAlert, ShieldCheck } from "lucide-react";
import { StatusBadge } from "@/components/shared/badge";
import { Card } from "@/components/shared/card";
import type { ExperimentSummary } from "@/types";
import { runStatusLabels } from "@/utils/labels";

export function ExperimentCard({ experiment }: { experiment: ExperimentSummary }) {
  const { methodology, latestRunStatus } = experiment;
  const run = latestRunStatus && runStatusLabels[latestRunStatus];
  return (
    <Card className="flex h-full flex-col p-5">
      <h3 className="leading-snug font-bold break-words">{experiment.name}</h3>
      <p className="mt-1 mb-4 line-clamp-3 text-muted">
        {experiment.description || "No description yet."}
      </p>
      <dl className="mt-auto space-y-1 border-t border-line pt-3 text-[13px]">
        <div className="flex min-h-6 items-center justify-between gap-4">
          <dt className="shrink-0 text-muted">Methodology</dt>
          <dd className="min-w-0 font-semibold">
            {methodology ? (
              <span className="flex items-center gap-1.5">
                {methodology.verified ? (
                  <ShieldCheck aria-hidden className="size-4 shrink-0 text-brand-accent" />
                ) : (
                  <ShieldAlert aria-hidden className="size-4 shrink-0 text-warning" />
                )}
                <span className="truncate" title={methodology.filename}>
                  {methodology.filename}
                </span>
                <span className="shrink-0 font-normal text-muted">
                  v{methodology.version}, {methodology.verified ? "verified" : "unverified"}
                </span>
              </span>
            ) : (
              <span className="font-normal text-muted">None linked</span>
            )}
          </dd>
        </div>
        <div className="flex min-h-6 items-center justify-between gap-4">
          <dt className="text-muted">Datasets</dt>
          <dd className="font-semibold tabular-nums">{experiment.datasetCount}</dd>
        </div>
        <div className="flex min-h-6 items-center justify-between gap-4">
          <dt className="text-muted">Latest validation</dt>
          <dd>
            {run ? (
              <StatusBadge tone={run.tone}>{run.label}</StatusBadge>
            ) : (
              <span className="text-muted">Not run</span>
            )}
          </dd>
        </div>
      </dl>
    </Card>
  );
}
