"use client";

import { ArrowRight, CircleCheck, Download, SearchX } from "lucide-react";
import Link from "next/link";
import { useState } from "react";
import { useCurrentProject } from "@/components/layout/project-context";
import { RunHeader } from "@/components/runs/run-header";
import { StatusBadge } from "@/components/shared/badge";
import { Button, ButtonLink } from "@/components/shared/button";
import { SearchInput, Select } from "@/components/shared/form";
import { PageHeader } from "@/components/shared/page-header";
import { SeverityIcon } from "@/components/shared/severity";
import {
  EmptyState,
  ErrorState,
  LoadingRegion,
  Skeleton,
  StaleNotice,
} from "@/components/shared/states";
import { useToast } from "@/components/shared/toast";
import { ExecutionPanel } from "@/components/validation/execution-panel";
import { usePolling } from "@/hooks/use-polling";
import { parseOption, useQueryParams } from "@/hooks/use-query-params";
import { useResource } from "@/hooks/use-resource";
import { projectScreenHref, reportsHref, runHref, validationHref } from "@/navigation/routes";
import { ServiceError, services } from "@/services";
import {
  type Finding,
  REVIEW_STATUSES,
  type RunResults,
  SEVERITIES,
  type Severity,
  VALIDATION_ENGINES,
} from "@/types";
import { cn } from "@/utils/cn";
import { pluralize } from "@/utils/format";
import {
  checkLabels,
  engineLabels,
  reviewStatusLabels,
  runStatusLabels,
  severityLabels,
} from "@/utils/labels";
import { exportFindings } from "./export-findings";
import { FindingPanel } from "./finding-panel";
import { FindingsTable } from "./findings-table";

export function ResultsScreen({ projectId, runId }: { projectId: string; runId: string }) {
  const { project } = useCurrentProject();
  const showToast = useToast();
  const results = useResource(`results:${runId}`, () => services.validation.getResults(runId));
  const status = results.data?.run.status;
  const active = status === "queued" || status === "running";
  usePolling(active, results.reload);

  const error =
    results.data && results.data.run.projectId !== projectId
      ? new ServiceError("not_found", "This validation run does not exist in this project.")
      : results.error;

  if (error) {
    return (
      <>
        <PageHeader context={project.data?.name} title="Validation Results" />
        <ErrorState
          error={error}
          onRetry={results.reload}
          action={
            <ButtonLink href={projectScreenHref(projectId, "results")}>
              View all runs
            </ButtonLink>
          }
        />
      </>
    );
  }
  if (!results.data) {
    return (
      <>
        <PageHeader context={project.data?.name} title="Validation Results" />
        <LoadingRegion label="Loading validation results">
          <Skeleton className="h-24" />
          <Skeleton className="h-96" />
        </LoadingRegion>
      </>
    );
  }

  const { run, findings } = results.data;
  const runLabel = runStatusLabels[run.status];
  const explanations = runHref(projectId, "explanations", run.id);
  const validation = validationHref(projectId, run.dataset.datasetId, run.dataset.version);
  return (
    <>
      <RunHeader
        title="Validation Results"
        projectName={project.data?.name}
        results={results.data}
        status={<StatusBadge tone={runLabel.tone}>{runLabel.label}</StatusBadge>}
        actions={
          <>
            <ButtonLink href={validation}>Return to Validation</ButtonLink>
            {run.status === "completed" && (
              <ButtonLink href={reportsHref(projectId, run.id)}>Reports</ButtonLink>
            )}
            {findings.length > 0 && (
              <>
                <Button
                  onClick={() => {
                    exportFindings(results.data);
                    showToast(`Exported ${pluralize(findings.length, "finding")}`);
                  }}
                >
                  <Download aria-hidden className="size-4" />
                  Export Findings
                </Button>
                <ButtonLink variant="primary" href={explanations}>
                  AI Explanations
                  <ArrowRight aria-hidden className="size-4" />
                </ButtonLink>
              </>
            )}
          </>
        }
      />
      <div className="space-y-6">
        {results.stale && <StaleNotice onRetry={results.reload} />}
        {run.status !== "completed" && <ExecutionPanel run={run} />}
        {run.status === "completed" && findings.length === 0 && (
          <EmptyState
            icon={CircleCheck}
            title="The checks found nothing to report"
            description="This covers only the checks that were turned on for this run. It does not prove that the data is correct."
          />
        )}
        {findings.length > 0 && (
          <Findings
            projectId={projectId}
            results={results.data}
            onChange={results.replace}
          />
        )}
      </div>
    </>
  );
}

const NO_FILTERS = { severity: null, source: null, category: null, review: null, q: null };

function useFindingFilters(findings: Finding[]) {
  const [params, setParams] = useQueryParams();
  // URL updates arrive in a transition, so the field keeps its own copy while typing.
  const [search, setSearch] = useState(params.get("q") ?? "");
  const categories = [...new Set(findings.map((finding) => finding.check))];
  const severity = parseOption(params.get("severity"), SEVERITIES);
  const source = parseOption(params.get("source"), VALIDATION_ENGINES);
  const category = parseOption(params.get("category"), categories);
  const review = parseOption(params.get("review"), REVIEW_STATUSES);
  const term = search.trim().toLowerCase();

  const visible = findings.filter(
    (finding) =>
      (!severity || finding.severity === severity) &&
      (!source || finding.engine === source) &&
      (!category || finding.check === category) &&
      (!review || finding.reviewStatus === review) &&
      (!term ||
        [finding.title, finding.description, finding.column ?? "", finding.id].some((text) =>
          text.toLowerCase().includes(term),
        )),
  );
  return {
    params,
    setParams,
    search,
    categories,
    severity,
    source,
    category,
    review,
    visible,
    active: Boolean(severity || source || category || review || term),
    changeSearch(value: string) {
      setSearch(value);
      setParams({ q: value.trim() || null });
    },
    clear() {
      setSearch("");
      setParams(NO_FILTERS);
    },
  };
}

interface FindingsProps {
  projectId: string;
  results: RunResults;
  onChange: (results: RunResults) => void;
}

function Findings({ projectId, results, onChange }: FindingsProps) {
  const { findings } = results;
  const filters = useFindingFilters(findings);
  const { setParams, visible } = filters;
  const openId = filters.params.get("finding");
  const position = visible.findIndex((finding) => finding.id === openId);
  const open = (findingId: string) => setParams({ finding: findingId });
  const unreviewed = findings.filter((item) => item.reviewStatus === "not_reviewed").length;

  const select = <T extends string>(
    label: string,
    name: keyof typeof NO_FILTERS,
    value: T | null,
    all: string,
    options: readonly T[],
    labelOf: (option: T) => string,
  ) => (
    <Select
      aria-label={label}
      value={value ?? ""}
      onChange={(event) => setParams({ [name]: event.target.value || null })}
      options={[
        { value: "", label: all },
        ...options.map((option) => ({ value: option, label: labelOf(option) })),
      ]}
    />
  );

  return (
    <>
      <SeveritySummary
        findings={findings}
        selected={filters.severity}
        onSelect={(severity) => setParams({ severity })}
      />
      <section aria-label="Findings" className="space-y-4">
        <div className="grid grid-cols-2 gap-3 xl:grid-cols-[minmax(0,1.6fr)_repeat(4,minmax(0,1fr))]">
          <SearchInput
            label="Search findings"
            placeholder="Search findings or columns"
            value={filters.search}
            onChange={filters.changeSearch}
            className="max-xl:col-span-2"
          />
          {select("Filter by severity", "severity", filters.severity, "All severities", SEVERITIES, (item) => severityLabels[item].label)}
          {select("Filter by validation source", "source", filters.source, "All sources", VALIDATION_ENGINES, (item) => engineLabels[item])}
          {select("Filter by category", "category", filters.category, "All categories", filters.categories, (item) => checkLabels[item])}
          {select("Filter by review status", "review", filters.review, "All review statuses", REVIEW_STATUSES, (item) => reviewStatusLabels[item].label)}
        </div>
        <div className="flex min-h-8 flex-wrap items-center justify-between gap-2 text-[13px] text-muted">
          <p role="status">
            {filters.active
              ? `${visible.length} of ${pluralize(findings.length, "finding")}`
              : pluralize(findings.length, "finding")}
            , {unreviewed} not reviewed yet
          </p>
          {filters.active && (
            <Button size="sm" variant="ghost" onClick={filters.clear}>
              Clear filters
            </Button>
          )}
        </div>
        {visible.length === 0 ? (
          <EmptyState
            icon={SearchX}
            title="No findings match"
            description="Change or clear the filters to see the other findings of this run."
            action={<Button onClick={filters.clear}>Clear filters</Button>}
          />
        ) : (
          <FindingsTable findings={visible} onOpen={open} />
        )}
        <p className="text-[13px] text-muted">
          Findings come from Python and are never changed.{" "}
          <Link
            href={runHref(projectId, "explanations", results.run.id)}
            className="font-semibold text-brand hover:underline"
          >
            AI Explanations
          </Link>{" "}
          are kept separately and only written when you ask.
        </p>
      </section>
      <FindingPanel
        projectId={projectId}
        // Found in the full list, so a new review status cannot close the open panel.
        finding={findings.find((finding) => finding.id === openId)}
        previousId={position > 0 ? visible[position - 1].id : undefined}
        nextId={position >= 0 ? visible[position + 1]?.id : undefined}
        onOpen={open}
        onClose={() => setParams({ finding: null })}
        onChange={onChange}
      />
    </>
  );
}

interface SeveritySummaryProps {
  findings: Finding[];
  selected: Severity | null;
  onSelect: (severity: Severity | null) => void;
}

/** Four totals that also filter the table. */
function SeveritySummary({ findings, selected, onSelect }: SeveritySummaryProps) {
  return (
    <div role="group" aria-label="Findings by severity" className="grid grid-cols-2 gap-3 lg:grid-cols-4">
      {SEVERITIES.map((severity) => {
        const pressed = severity === selected;
        return (
          <button
            key={severity}
            type="button"
            aria-pressed={pressed}
            onClick={() => onSelect(pressed ? null : severity)}
            className={cn(
              "rounded-xl border px-4 py-3.5 text-left shadow-xs transition-colors sm:px-5",
              pressed ? "border-brand-accent bg-brand-tint" : "border-line bg-white hover:border-gray-300",
            )}
          >
            <span className="flex items-center gap-1.5 text-[13px] font-semibold text-muted">
              <SeverityIcon severity={severity} />
              {severityLabels[severity].plural}
            </span>
            <span className="mt-1 block text-2xl font-bold tabular-nums">
              {findings.filter((finding) => finding.severity === severity).length}
            </span>
          </button>
        );
      })}
    </div>
  );
}
