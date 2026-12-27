"use client";

import { FilePlus2, SearchX, ShieldCheck, Sparkles } from "lucide-react";
import Link from "next/link";
import { useState } from "react";
import { StatusBadge } from "@/components/shared/badge";
import { Button, ButtonLink } from "@/components/shared/button";
import { type Column, DataTable } from "@/components/shared/data-table";
import { SearchInput, Select, TextInput } from "@/components/shared/form";
import { FindingCountList } from "@/components/shared/severity";
import { EmptyState } from "@/components/shared/states";
import { parseOption, useQueryParams } from "@/hooks/use-query-params";
import { projectScreenHref, runHref } from "@/navigation/routes";
import { RUN_STATUSES, type RunStatus, type ValidationRunSummary } from "@/types";
import { formatDateTime, pluralize, toDateValue } from "@/utils/format";
import { runStatusLabels } from "@/utils/labels";

export const HISTORY_FILTERS = ["q", "dataset", "methodology", "status", "from", "to"] as const;
const NO_FILTERS = Object.fromEntries(HISTORY_FILTERS.map((name) => [name, null]));
const NO_METHODOLOGY = "none";

interface HistoryTabProps {
  projectId: string;
  runs: ValidationRunSummary[];
  onGenerate: (runId: string) => void;
}

function toOptions(items: [value: string, label: string][]) {
  return [...new Map(items)].map(([value, label]) => ({ value, label }));
}

export function HistoryTab({ projectId, runs, onGenerate }: HistoryTabProps) {
  const [params, setParams] = useQueryParams();
  // URL updates arrive in a transition, so the field keeps its own copy while typing.
  const [search, setSearch] = useState(params.get("q") ?? "");
  const dataset = params.get("dataset");
  const methodology = params.get("methodology");
  const status = parseOption(params.get("status"), RUN_STATUSES);
  const from = params.get("from") ?? "";
  const to = params.get("to") ?? "";
  const term = search.trim().toLowerCase();
  const filtered = Boolean(term || dataset || methodology || status || from || to);

  const visible = runs.filter((run) => {
    const day = toDateValue(run.startedAt);
    const text = `${run.id} ${run.dataset.name} ${run.methodology?.filename ?? ""}`;
    return (
      (!term || text.toLowerCase().includes(term)) &&
      (!dataset || run.dataset.datasetId === dataset) &&
      (!methodology || (run.methodology?.documentId ?? NO_METHODOLOGY) === methodology) &&
      (!status || run.status === status) &&
      (!from || day >= from) &&
      (!to || day <= to)
    );
  });
  const clear = () => {
    setSearch("");
    setParams(NO_FILTERS);
  };

  if (runs.length === 0) {
    return (
      <EmptyState
        icon={ShieldCheck}
        title="No validation runs yet"
        description="Every run is kept here with the exact versions it used."
        action={
          <ButtonLink variant="primary" href={projectScreenHref(projectId, "validation")}>
            Go to Validation
          </ButtonLink>
        }
      />
    );
  }

  const columns: Column<ValidationRunSummary>[] = [
    {
      id: "run",
      header: "Run and dataset",
      cell: (run) => (
        <div className="min-w-36">
          <Link
            href={runHref(projectId, "results", run.id)}
            className="font-bold hover:text-brand hover:underline"
          >
            {run.id}
          </Link>
          <p className="text-[13px]">
            {run.dataset.name} v{run.dataset.version}
          </p>
          <p className="text-[13px] text-muted xl:hidden">{formatDateTime(run.startedAt)}</p>
          <div className="mt-1.5 sm:hidden">
            <RunStatusBadge status={run.status} />
          </div>
        </div>
      ),
    },
    {
      id: "methodology",
      header: "Methodology",
      hideBelow: "xl",
      cell: (run) => (
        <span className="text-[13px] wrap-anywhere">
          {run.methodology
            ? `${run.methodology.filename} v${run.methodology.version}`
            : "Not used"}
        </span>
      ),
    },
    {
      id: "started",
      header: "Started",
      hideBelow: "xl",
      cell: (run) => (
        <span className="text-[13px] whitespace-nowrap text-muted">
          {formatDateTime(run.startedAt)}
        </span>
      ),
    },
    {
      id: "findings",
      header: "Findings",
      hideBelow: "md",
      cell: (run) =>
        run.findingCounts ? (
          <FindingCountList counts={run.findingCounts} />
        ) : (
          <span className="text-muted">
            {run.status === "failed" ? "None recorded" : "Not finished"}
          </span>
        ),
    },
    {
      id: "status",
      header: "Status",
      hideBelow: "sm",
      cell: (run) => <RunStatusBadge status={run.status} />,
    },
    {
      id: "actions",
      header: "Actions",
      align: "right",
      cell: (run) =>
        run.status === "completed" && (
          <div className="flex items-center justify-end gap-1">
            <ButtonLink
              size="sm"
              variant="ghost"
              href={runHref(projectId, "explanations", run.id)}
              aria-label={`AI Explanations of ${run.id}`}
              title="AI Explanations"
            >
              <Sparkles aria-hidden className="size-4" />
              <span className="max-[1400px]:hidden">Explanations</span>
            </ButtonLink>
            <Button
              size="sm"
              aria-label={`Generate a report for ${run.id}`}
              title="Generate a report"
              onClick={() => onGenerate(run.id)}
            >
              <FilePlus2 aria-hidden className="size-4" />
              <span className="max-[1400px]:hidden">Report</span>
            </Button>
          </div>
        ),
    },
  ];

  return (
    <div className="space-y-4">
      <div className="grid grid-cols-2 gap-3 xl:grid-cols-[minmax(0,1.5fr)_repeat(3,minmax(0,1fr))_auto]">
        <SearchInput
          label="Search validation runs"
          placeholder="Search runs"
          value={search}
          onChange={(value) => {
            setSearch(value);
            setParams({ q: value.trim() || null });
          }}
          className="max-xl:col-span-2"
        />
        <Select
          aria-label="Filter by dataset"
          value={dataset ?? ""}
          onChange={(event) => setParams({ dataset: event.target.value || null })}
          options={[
            { value: "", label: "All datasets" },
            ...toOptions(runs.map((run) => [run.dataset.datasetId, run.dataset.name])),
          ]}
        />
        <Select
          aria-label="Filter by methodology"
          value={methodology ?? ""}
          onChange={(event) => setParams({ methodology: event.target.value || null })}
          options={[
            { value: "", label: "All methodologies" },
            ...toOptions(
              runs.map(({ methodology: item }) =>
                item
                  ? [item.documentId, `${item.filename} v${item.version}`]
                  : [NO_METHODOLOGY, "Not used"],
              ),
            ),
          ]}
        />
        <Select
          aria-label="Filter by status"
          value={status ?? ""}
          onChange={(event) => setParams({ status: event.target.value || null })}
          options={[
            { value: "", label: "All statuses" },
            ...RUN_STATUSES.map((value) => ({ value, label: runStatusLabels[value].label })),
          ]}
          className="max-xl:col-span-2 max-xl:sm:col-span-1"
        />
        <div className="flex gap-2 max-sm:col-span-2">
          <DateField label="From" value={from} max={to} onChange={(value) => setParams({ from: value })} />
          <DateField label="To" value={to} min={from} onChange={(value) => setParams({ to: value })} />
        </div>
      </div>
      <div className="flex min-h-8 items-center justify-between gap-2 text-[13px] text-muted">
        <p role="status">
          {filtered
            ? `${visible.length} of ${pluralize(runs.length, "run")}`
            : pluralize(runs.length, "run")}
        </p>
        {filtered && (
          <Button size="sm" variant="ghost" onClick={clear}>
            Clear filters
          </Button>
        )}
      </div>
      {visible.length === 0 ? (
        <EmptyState
          icon={SearchX}
          title="No matching runs"
          description="No validation run matches this search and these filters."
          action={<Button onClick={clear}>Clear filters</Button>}
        />
      ) : (
        <DataTable
          caption="Validation history"
          columns={columns}
          rows={visible}
          rowKey={(run) => run.id}
        />
      )}
    </div>
  );
}

function RunStatusBadge({ status }: { status: RunStatus }) {
  const { label, tone } = runStatusLabels[status];
  return <StatusBadge tone={tone}>{label}</StatusBadge>;
}

interface DateFieldProps {
  label: string;
  value: string;
  min?: string;
  max?: string;
  onChange: (value: string | null) => void;
}

function DateField({ label, value, min, max, onChange }: DateFieldProps) {
  return (
    <label className="flex min-w-0 flex-1 items-center gap-1.5 text-[13px] text-muted">
      {label}
      <TextInput
        type="date"
        value={value}
        min={min || undefined}
        max={max || undefined}
        onChange={(event) => onChange(event.target.value || null)}
        className="min-w-0 px-2 xl:w-34"
      />
    </label>
  );
}
