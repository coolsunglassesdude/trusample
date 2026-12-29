"use client";

import { ArrowRight, CircleCheck, Download, LoaderCircle, RotateCw, Sparkles } from "lucide-react";
import { useRef, useState } from "react";
import { useCurrentProject } from "@/components/layout/project-context";
import { RunHeader } from "@/components/runs/run-header";
import { StatusBadge } from "@/components/shared/badge";
import { Button, ButtonLink } from "@/components/shared/button";
import { ConfirmDialog } from "@/components/shared/dialog";
import { PageHeader } from "@/components/shared/page-header";
import { ProgressBar } from "@/components/shared/progress-bar";
import { StatStrip } from "@/components/shared/stat-strip";
import {
  EmptyState,
  ErrorState,
  InlineError,
  LoadingRegion,
  Skeleton,
  StaleNotice,
} from "@/components/shared/states";
import { useToast } from "@/components/shared/toast";
import { usePolling } from "@/hooks/use-polling";
import { useQueryParams } from "@/hooks/use-query-params";
import { useResource } from "@/hooks/use-resource";
import { useSubmission } from "@/hooks/use-submission";
import { projectScreenHref, reportsHref, runHref } from "@/navigation/routes";
import { services } from "@/services";
import type { ExplanationStatus, FindingExplanations, RunExplanations } from "@/types";
import { pluralize } from "@/utils/format";
import type { Label } from "@/utils/labels";
import { AiConsentDialog } from "./ai-consent-dialog";
import { ExplanationView } from "./explanation-view";
import { exportExplanations } from "./export-explanations";
import { FindingsNav } from "./findings-nav";

export function ExplanationsScreen({ projectId, runId }: { projectId: string; runId: string }) {
  const { project } = useCurrentProject();
  const run = useResource(`explanations:${projectId}:${runId}`, () =>
    services.explanations.get(projectId, runId),
  );
  usePolling(
    run.data?.explanations.some((item) => item.status === "generating") ?? false,
    run.reload,
  );

  if (run.error) {
    return (
      <>
        <PageHeader context={project.data?.name} title="AI Explanations" />
        <ErrorState
          error={run.error}
          onRetry={run.reload}
          action={
            <ButtonLink href={projectScreenHref(projectId, "explanations")}>
              View all runs
            </ButtonLink>
          }
        />
      </>
    );
  }
  if (!run.data) {
    return (
      <>
        <PageHeader context={project.data?.name} title="AI Explanations" />
        <LoadingRegion label="Loading AI explanations">
          <Skeleton className="h-24" />
          <div className="grid gap-6 lg:grid-cols-[17rem_minmax(0,1fr)]">
            <Skeleton className="h-96" />
            <Skeleton className="h-96" />
          </div>
        </LoadingRegion>
      </>
    );
  }
  return (
    <ExplanationWorkspace
      projectId={projectId}
      projectName={project.data?.name}
      data={run.data}
      stale={run.stale}
      onRetry={run.reload}
      onChange={run.replace}
    />
  );
}

function describeProgress(items: FindingExplanations[]): Label {
  const count = (status: ExplanationStatus) =>
    items.filter((item) => item.status === status).length;
  if (count("generating") > 0) return { label: "Generating", tone: "blue" };
  if (count("failed") > 0) return { label: `${count("failed")} failed`, tone: "red" };
  if (count("not_generated") === items.length) return { label: "Not generated", tone: "neutral" };
  if (count("not_generated") > 0) return { label: "Partly generated", tone: "amber" };
  return { label: "Generated", tone: "green" };
}

interface ExplanationWorkspaceProps {
  projectId: string;
  projectName?: string;
  data: RunExplanations;
  stale: boolean;
  onRetry: () => void;
  onChange: (next: RunExplanations) => void;
}

function ExplanationWorkspace({
  projectId,
  projectName,
  data,
  stale,
  onRetry,
  onChange,
}: ExplanationWorkspaceProps) {
  const [params, setParams] = useQueryParams();
  const { submit, saving, failure } = useSubmission();
  const [confirming, setConfirming] = useState(false);
  const [leftOut, setLeftOut] = useState(0);
  /** The findings that wait for the answer in the consent dialog. */
  const [awaitingConsent, setAwaitingConsent] = useState<string[] | null>(null);
  const requestArea = useRef<HTMLDivElement>(null);
  const showToast = useToast();
  const { run, findings, explanations } = data;
  const results = runHref(projectId, "results", run.id);

  const idsWith = (status: ExplanationStatus) =>
    explanations.filter((item) => item.status === status).map((item) => item.findingId);
  const pending = idsWith("not_generated");
  const failed = idsWith("failed");
  const completed = idsWith("completed");
  const generating = idsWith("generating").length > 0;
  const busy = saving || generating;
  const submitted = findings.length - pending.length;
  const latest = explanations.flatMap((item) => item.versions.slice(0, 1));
  // The newest feedback counts, so regenerating does not drop a finding from the total.
  const toInvestigate = explanations.filter(
    (item) => item.versions.find((version) => version.feedback)?.feedback?.rating === "investigate",
  ).length;

  /** The only place that asks Claude for anything. Every caller is a button. */
  const generate = (findingIds: string[]) => {
    setLeftOut(0);
    return submit(
      async () => {
        const consent = await services.explanations.getConsent();
        if (consent && !consent.givenAt) return null;
        return services.explanations.generate(projectId, run.id, findingIds);
      },
      (requested) => {
        if (!requested) {
          setAwaitingConsent(findingIds);
          return;
        }
        const { leftOut, ...next } = requested;
        setLeftOut(leftOut);
        onChange(next);
      },
    );
  };

  const selectedIndex = Math.max(
    0,
    findings.findIndex((finding) => finding.id === params.get("finding")),
  );
  const selected = findings.at(selectedIndex);
  const status = describeProgress(explanations);

  return (
    <>
      <RunHeader
        title="AI Explanations"
        projectName={projectName}
        results={data}
        status={
          findings.length > 0 && <StatusBadge tone={status.tone}>{status.label}</StatusBadge>
        }
        actions={
          <>
            <ButtonLink href={results}>Back to Validation Results</ButtonLink>
            {latest.length > 0 && (
              <Button
                onClick={() =>
                  showToast(`Exported ${pluralize(exportExplanations(data), "explanation")}`)
                }
              >
                <Download aria-hidden className="size-4" />
                Export Explanations
              </Button>
            )}
            <ButtonLink href={reportsHref(projectId, run.id)}>
              Proceed to Reports & History
              <ArrowRight aria-hidden className="size-4" />
            </ButtonLink>
          </>
        }
      />
      <div className="space-y-6">
        {stale && <StaleNotice onRetry={onRetry} />}
        {!selected && (
          <EmptyState
            icon={CircleCheck}
            title="Nothing to explain"
            description={
              run.status === "completed"
                ? "This run has no findings."
                : "Explanations are available once a run completes with findings."
            }
          />
        )}
        {selected && (
          <>
            <StatStrip
              label="Explanation summary"
              stats={[
                {
                  label: "Findings submitted",
                  value: submitted,
                  hint: `Of ${pluralize(findings.length, "finding")}`,
                },
                { label: "Explanations generated", value: latest.length },
                {
                  label: "Need further investigation",
                  value: toInvestigate,
                  hint: "Marked by you",
                },
                {
                  label: "Insufficient evidence",
                  value: latest.filter((item) => !item.sufficientEvidence).length,
                  hint: "No supporting research",
                },
              ]}
            />
            <div
              ref={requestArea}
              tabIndex={-1}
              data-tour="generate-explanations"
              className="space-y-3 rounded-xl border border-brand-accent/30 bg-brand-tint px-4 py-3.5 sm:px-5"
            >
              <div className="flex flex-wrap items-center justify-between gap-3">
                <p className="min-w-0 flex-1 basis-72">
                  {generating
                    ? `Explaining the findings: ${completed.length + failed.length} of ${submitted} finished.`
                    : describeNextStep(pending.length, failed.length)}
                </p>
                <div className="flex flex-wrap gap-2">
                  {failed.length > 0 && (
                    <Button disabled={busy} onClick={() => generate(failed)}>
                      <RotateCw aria-hidden className="size-4" />
                      Retry Failed Explanations
                    </Button>
                  )}
                  {pending.length > 0 && (
                    <Button variant="primary" disabled={busy} onClick={() => generate(pending)}>
                      {busy ? (
                        <LoaderCircle aria-hidden className="size-4 motion-safe:animate-spin" />
                      ) : (
                        <Sparkles aria-hidden className="size-4" />
                      )}
                      Generate Explanations
                    </Button>
                  )}
                  {pending.length === 0 && completed.length > 0 && (
                    <Button disabled={busy} onClick={() => setConfirming(true)}>
                      <RotateCw aria-hidden className="size-4" />
                      Regenerate Explanations
                    </Button>
                  )}
                </div>
              </div>
              {generating && (
                <ProgressBar
                  label="Explanation progress"
                  value={(completed.length + failed.length) / submitted}
                />
              )}
              {leftOut > 0 && (
                <p role="status" className="text-gray-600">
                  {pluralize(leftOut, "finding")} did not fit in the limit for explanations and{" "}
                  {leftOut === 1 ? "was" : "were"} not sent to Claude. Try again later for the rest.
                </p>
              )}
              {failure && <InlineError>{failure}</InlineError>}
            </div>
            <div className="grid items-start gap-6 lg:grid-cols-[17rem_minmax(0,1fr)]">
              <div className="lg:sticky lg:top-20">
                <FindingsNav
                  findings={findings}
                  explanations={explanations}
                  selectedId={selected.id}
                  onSelect={(findingId) => setParams({ finding: findingId })}
                />
              </div>
              <ExplanationView
                key={selected.id}
                projectId={projectId}
                dataset={run.dataset}
                finding={selected}
                item={explanations[selectedIndex]}
                busy={busy}
                onGenerate={generate}
                onChange={onChange}
              />
            </div>
          </>
        )}
      </div>
      <ConfirmDialog
        open={confirming}
        title={`Regenerate ${pluralize(completed.length, "explanation")}?`}
        description="Claude will write a new version for each of them. Earlier versions and your feedback are kept."
        confirmLabel="Regenerate"
        variant="primary"
        onConfirm={() => {
          setConfirming(false);
          generate(completed);
        }}
        onCancel={() => setConfirming(false)}
      />
      <AiConsentDialog
        open={awaitingConsent !== null}
        onAgreed={() => {
          setAwaitingConsent(null);
          if (awaitingConsent) generate(awaitingConsent);
        }}
        onDecline={() => {
          setAwaitingConsent(null);
          // The button was disabled when the dialog opened, so the browser can't return to it.
          setTimeout(() => requestArea.current?.focus());
        }}
      />
    </>
  );
}

function describeNextStep(pending: number, failed: number): string {
  if (failed > 0) {
    return `${pluralize(failed, "explanation")} could not be generated. Everything else is saved.`;
  }
  if (pending > 0) {
    return `${pluralize(pending, "finding")} ${pending === 1 ? "has" : "have"} no explanation yet. Claude is only asked when you click Generate Explanations.`;
  }
  return "Every finding has an explanation. Regenerating adds a new version and keeps the earlier ones.";
}
