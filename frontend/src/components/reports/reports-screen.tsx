"use client";

import { FilePlus2 } from "lucide-react";
import { useState } from "react";
import { useCurrentProject } from "@/components/layout/project-context";
import { Button, ButtonLink } from "@/components/shared/button";
import { MetadataList } from "@/components/shared/metadata-list";
import { PageHeader } from "@/components/shared/page-header";
import { StatStrip } from "@/components/shared/stat-strip";
import { ErrorState, LoadingRegion, Skeleton, StaleNotice } from "@/components/shared/states";
import { Tabs } from "@/components/shared/tabs";
import { usePolling } from "@/hooks/use-polling";
import { parseOption, useQueryParams } from "@/hooks/use-query-params";
import { useResource } from "@/hooks/use-resource";
import { projectScreenHref, routes, runHref } from "@/navigation/routes";
import { services } from "@/services";
import type { ReportSummary, ValidationRunSummary } from "@/types";
import { formatRelative } from "@/utils/format";
import { GenerateReportDialog, type ReportDraft } from "./generate-report-dialog";
import { HISTORY_FILTERS, HistoryTab } from "./history-tab";
import { ReportPanel } from "./report-panel";
import { REPORT_FILTERS, ReportsTab } from "./reports-tab";

const TABS = ["history", "reports"] as const;
const NO_FILTERS = Object.fromEntries(
  [...HISTORY_FILTERS, ...REPORT_FILTERS].map((name) => [name, null]),
);

export function ReportsScreen({ projectId }: { projectId: string }) {
  const { project } = useCurrentProject();
  const datasets = useResource(`datasets:${projectId}`, () => services.datasets.list(projectId));
  const experiments = useResource(`experiments:${projectId}`, () =>
    services.projects.listExperiments(projectId),
  );
  const runs = useResource(`runs:${projectId}`, () => services.validation.listRuns(projectId));
  const reports = useResource(`reports:${projectId}`, () => services.reports.list(projectId));
  usePolling(
    runs.data?.some((run) => run.status === "running" || run.status === "queued") ?? false,
    runs.reload,
  );
  usePolling(
    reports.data?.some((report) => report.status === "generating") ?? false,
    reports.reload,
  );

  const resources = [datasets, experiments, runs, reports];
  const error = resources.find((item) => item.error && !item.data)?.error;
  const retry = () => resources.forEach((item) => item.reload());
  const latest = runs.data?.[0];
  const ready = !error && datasets.data && experiments.data && runs.data && reports.data;

  return (
    <>
      <PageHeader
        context={project.data?.name}
        title="Reports & History"
        description="Every validation run and report of this project. Nothing here is ever replaced."
      >
        {ready && (
          <MetadataList
            items={[
              {
                label: experiments.data.length === 1 ? "Experiment" : "Experiments",
                value:
                  experiments.data.length === 1
                    ? experiments.data[0].name
                    : String(experiments.data.length),
              },
              {
                label: "Datasets",
                value: String(datasets.data.filter((item) => item.isLatest).length),
                href: projectScreenHref(projectId, "datasets"),
              },
              latest
                ? {
                    label: "Latest validation run",
                    value: `${latest.id}, ${latest.dataset.name} v${latest.dataset.version}`,
                    href: runHref(projectId, "results", latest.id),
                  }
                : { label: "Latest validation run", value: "None" },
            ]}
          />
        )}
      </PageHeader>
      {error && (
        <ErrorState
          error={error}
          onRetry={retry}
          action={<ButtonLink href={routes.projects}>View All Projects</ButtonLink>}
        />
      )}
      {!error && !ready && (
        <LoadingRegion label="Loading reports and history">
          <Skeleton className="h-24" />
          <Skeleton className="h-96" />
        </LoadingRegion>
      )}
      {ready && (
        <div className="space-y-6">
          {resources.some((item) => item.stale) && <StaleNotice onRetry={retry} />}
          <ReportsContent
            projectId={projectId}
            runs={runs.data}
            reports={reports.data}
            onReportsChanged={reports.reload}
          />
        </div>
      )}
    </>
  );
}

interface ReportsContentProps {
  projectId: string;
  runs: ValidationRunSummary[];
  reports: ReportSummary[];
  onReportsChanged: () => void;
}

function ReportsContent({ projectId, runs, reports, onReportsChanged }: ReportsContentProps) {
  const [params, setParams] = useQueryParams();
  const [draft, setDraft] = useState<ReportDraft | null>(null);
  /** Counts requests. A new one clears the list filters, so the new report is visible. */
  const [requests, setRequests] = useState(0);
  const tab = parseOption(params.get("tab"), TABS) ?? "history";
  const reportId = params.get("report");
  const completed = runs.filter((run) => run.status === "completed");
  const failed = reports.filter((report) => report.status === "failed").length;
  const activity = [
    ...runs.map((run) => run.startedAt),
    ...reports.map((report) => report.requestedAt),
  ].sort();
  const newest = activity.at(-1);

  function openDraft(runId: string | null) {
    const run = completed.find((item) => item.id === runId) ?? completed[0];
    if (run) setDraft({ runId: run.id, type: "validation" });
  }

  return (
    <>
      <StatStrip
        label="Reports and history statistics"
        stats={[
          { label: "Validation runs", value: runs.length },
          {
            label: "Generated reports",
            value: reports.length,
            hint: failed > 0 ? `${failed} failed` : "All versions",
          },
          {
            label: "Ready to download",
            value: reports.filter((report) => report.status === "ready").length,
          },
          { label: "Most recent activity", value: newest ? formatRelative(newest) : "None yet" },
        ]}
      />
      <div className="relative">
        {completed.length > 0 && (
          <Button
            data-tour="generate-report"
            variant="primary"
            onClick={() => openDraft(params.get("run"))}
            className="max-sm:mb-3 max-sm:w-full sm:absolute sm:top-1 sm:right-0 sm:h-8 sm:px-3 sm:text-[13px]"
          >
            <FilePlus2 aria-hidden className="size-4" />
            Generate Report
          </Button>
        )}
        <Tabs
          label="Reports and history"
          value={tab}
          onChange={(next) => setParams({ ...NO_FILTERS, tab: next === "history" ? null : next })}
          tabs={[
            { value: "history", label: "Validation History", count: runs.length },
            { value: "reports", label: "Generated Reports", count: reports.length },
          ]}
        >
          {tab === "history" ? (
            <HistoryTab projectId={projectId} runs={runs} onGenerate={openDraft} />
          ) : (
            <ReportsTab
              key={requests}
              projectId={projectId}
              reports={reports}
              runIds={completed.map((run) => run.id)}
              onOpen={(id) => setParams({ report: id })}
              onGenerate={() => openDraft(params.get("run"))}
            />
          )}
        </Tabs>
      </div>
      <ReportPanel
        projectId={projectId}
        reportId={reportId}
        onClose={() => {
          setParams({ report: null });
          // The table may still show the report as unfinished.
          onReportsChanged();
        }}
        onGenerateAgain={({ runId, type }) => {
          setParams({ report: null });
          setDraft({ runId, type });
        }}
      />
      <GenerateReportDialog
        projectId={projectId}
        draft={draft}
        runs={completed}
        reports={reports}
        onClose={() => setDraft(null)}
        onRequested={(report) => {
          setDraft(null);
          setRequests(requests + 1);
          onReportsChanged();
          setParams({ ...NO_FILTERS, tab: "reports", report: report.id });
        }}
      />
    </>
  );
}
