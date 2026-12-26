"use client";

import { Circle, CircleCheck, CircleSlash, LoaderCircle, type LucideIcon, X } from "lucide-react";
import { StatusBadge } from "@/components/shared/badge";
import { ButtonLink, IconButton } from "@/components/shared/button";
import { Card } from "@/components/shared/card";
import { ProgressBar } from "@/components/shared/progress-bar";
import { SeverityIcon } from "@/components/shared/severity";
import { InlineError } from "@/components/shared/states";
import { runHref } from "@/navigation/routes";
import {
  type CheckResult,
  type CheckStatus,
  SEVERITIES,
  VALIDATION_ENGINES,
  type ValidationEngine,
  type ValidationRunDetails,
} from "@/types";
import { cn } from "@/utils/cn";
import { formatDateTime, pluralize } from "@/utils/format";
import { checkLabels, checkStatusLabels, engineLabels, runStatusLabels, severityLabels } from "@/utils/labels";

const statusIcons: Record<CheckStatus, { icon: LucideIcon; className: string }> = {
  waiting: { icon: Circle, className: "text-gray-300" },
  running: { icon: LoaderCircle, className: "text-info motion-safe:animate-spin" },
  completed: { icon: CircleCheck, className: "text-brand-accent" },
  not_completed: { icon: CircleSlash, className: "text-muted" },
};

export function ExecutionPanel({
  run,
  onClose,
}: {
  run: ValidationRunDetails;
  /** Leave out where the panel cannot be dismissed. */
  onClose?: () => void;
}) {
  const status = runStatusLabels[run.status];
  const active = run.status === "queued" || run.status === "running";
  const completed = run.checks.filter((check) => check.status === "completed");
  const results = runHref(run.projectId, "results", run.id);

  return (
    <Card className="p-5">
      <div className="flex items-start justify-between gap-3">
        <div className="min-w-0">
          <div className="flex flex-wrap items-center gap-x-3 gap-y-1">
            <h2 className="text-base font-bold">Run {run.id}</h2>
            <StatusBadge tone={status.tone}>{status.label}</StatusBadge>
          </div>
          <p className="mt-1 break-words text-muted">
            {run.dataset.name} v{run.dataset.version}
            {run.methodology &&
              `, checked against ${run.methodology.filename} v${run.methodology.version}`}
            . Started {formatDateTime(run.startedAt)}.
          </p>
        </div>
        {!active && onClose && (
          <IconButton label="Close run summary" onClick={onClose} className="-mt-1.5 -mr-2">
            <X aria-hidden className="size-5" />
          </IconButton>
        )}
      </div>

      <div className="mt-4 space-y-2">
        <ProgressBar
          label="Validation progress"
          value={completed.length / run.checks.length}
          failed={run.status === "failed"}
        />
        <p role="status" className="text-[13px] font-semibold text-muted">
          {completed.length} of {pluralize(run.checks.length, "check")} completed
        </p>
      </div>
      {run.failureReason && (
        <div className="mt-3">
          <InlineError>{run.failureReason} No findings were recorded.</InlineError>
        </div>
      )}

      {run.status !== "failed" && <SeverityTotals checks={completed} />}

      <div className="mt-5 grid gap-x-8 gap-y-5 md:grid-cols-2">
        {VALIDATION_ENGINES.map((engine) => (
          <EngineProgress
            key={engine}
            engine={engine}
            checks={run.checks.filter((check) => check.engine === engine)}
          />
        ))}
      </div>

      {run.status === "completed" && results && (
        <div className="mt-5 flex justify-end border-t border-line pt-4">
          <ButtonLink variant="primary" href={results}>
            View Results
          </ButtonLink>
        </div>
      )}
    </Card>
  );
}

function SeverityTotals({ checks }: { checks: CheckResult[] }) {
  return (
    <dl aria-label="Findings so far" className="mt-4 grid grid-cols-2 gap-3 sm:grid-cols-4">
      {SEVERITIES.map((severity) => (
        <div key={severity} className="rounded-lg border border-line px-3 py-2">
          <dt className="flex items-center gap-1.5 text-[13px] font-semibold text-muted">
            <SeverityIcon severity={severity} />
            {severityLabels[severity].plural}
          </dt>
          <dd className="mt-0.5 text-xl font-bold tabular-nums">
            {checks.reduce((total, check) => total + (check.findingCounts?.[severity] ?? 0), 0)}
          </dd>
        </div>
      ))}
    </dl>
  );
}

function describeEngine(checks: CheckResult[]): string {
  if (checks.length === 0) return "Not included";
  const statuses = new Set(checks.map((check) => check.status));
  if (statuses.has("not_completed")) return checkStatusLabels.not_completed;
  if (statuses.size === 1 && statuses.has("completed")) return checkStatusLabels.completed;
  if (statuses.size === 1 && statuses.has("waiting")) return checkStatusLabels.waiting;
  return checkStatusLabels.running;
}

function EngineProgress({ engine, checks }: { engine: ValidationEngine; checks: CheckResult[] }) {
  return (
    <section aria-label={engineLabels[engine]}>
      <div className="flex items-baseline justify-between gap-3 border-b border-line pb-2">
        <h3 className="font-bold">{engineLabels[engine]}</h3>
        <p className="shrink-0 text-[13px] font-semibold text-muted">{describeEngine(checks)}</p>
      </div>
      <ul className="mt-2 space-y-1.5">
        {checks.map((result) => {
          const { icon: Icon, className } = statusIcons[result.status];
          const counts = result.findingCounts;
          const total = counts && SEVERITIES.reduce((sum, severity) => sum + counts[severity], 0);
          return (
            <li key={result.check} className="flex items-center gap-2">
              <Icon aria-hidden className={cn("size-4 shrink-0", className)} />
              <span className={cn(result.status === "waiting" && "text-muted")}>
                {checkLabels[result.check]}
                <span className="sr-only">: {checkStatusLabels[result.status]}</span>
              </span>
              {total !== null && (
                <span className="ml-auto text-[13px] text-muted tabular-nums">
                  {pluralize(total, "finding")}
                </span>
              )}
            </li>
          );
        })}
      </ul>
    </section>
  );
}
