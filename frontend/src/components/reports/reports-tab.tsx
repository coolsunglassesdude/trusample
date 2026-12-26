"use client";

import { Download, FileText, SearchX } from "lucide-react";
import Link from "next/link";
import { useState } from "react";
import { Button, IconButton } from "@/components/shared/button";
import { type Column, DataTable } from "@/components/shared/data-table";
import { SearchInput, Select } from "@/components/shared/form";
import { EmptyState, InlineError } from "@/components/shared/states";
import { parseOption, useQueryParams } from "@/hooks/use-query-params";
import { runHref } from "@/navigation/routes";
import { REPORT_TYPES, type ReportSummary } from "@/types";
import { formatDateTime, pluralize } from "@/utils/format";
import { reportTypeLabels } from "@/utils/labels";
import { ContentBadge, ReportStatusBadge } from "./report-badges";
import { useReportDownload } from "./use-report-download";

export const REPORT_FILTERS = ["q", "type", "run"] as const;
const NO_FILTERS = Object.fromEntries(REPORT_FILTERS.map((name) => [name, null]));

interface ReportsTabProps {
  projectId: string;
  reports: ReportSummary[];
  /** Runs that can be reported on. */
  runIds: string[];
  onOpen: (reportId: string) => void;
  onGenerate: () => void;
}

export function ReportsTab({ projectId, reports, runIds, onOpen, onGenerate }: ReportsTabProps) {
  const [params, setParams] = useQueryParams();
  // URL updates arrive in a transition, so the field keeps its own copy while typing.
  const [search, setSearch] = useState(params.get("q") ?? "");
  const { download, downloading, failure } = useReportDownload();
  const type = parseOption(params.get("type"), REPORT_TYPES);
  const runId = params.get("run");
  const term = search.trim().toLowerCase();
  const filtered = Boolean(term || type || runId);

  const visible = reports.filter(
    (report) =>
      (!term || `${report.id} ${report.name} ${report.runId}`.toLowerCase().includes(term)) &&
      (!type || report.type === type) &&
      (!runId || report.runId === runId),
  );
  const clear = () => {
    setSearch("");
    setParams(NO_FILTERS);
  };
  const generate = (
    <Button variant="primary" disabled={runIds.length === 0} onClick={onGenerate}>
      Generate Report
    </Button>
  );

  // A run without a report gets its own message, as long as nothing else narrows the list.
  const emptyRun = !term && !type ? runId : null;
  const canReport = emptyRun !== null && runIds.includes(emptyRun);

  if (reports.length === 0 && !runId) {
    return (
      <EmptyState
        icon={FileText}
        title="No reports yet"
        description={
          runIds.length > 0
            ? "Generate a PDF from any completed run. Every version is kept here."
            : "Reports need a completed validation run."
        }
        action={generate}
      />
    );
  }

  const columns: Column<ReportSummary>[] = [
    {
      id: "report",
      header: "Report",
      cell: (report) => (
        <div className="min-w-44">
          <button
            type="button"
            onClick={() => onOpen(report.id)}
            className="text-left font-bold hover:text-brand hover:underline"
          >
            {report.name}
          </button>
          <p className="text-[13px] text-muted">
            {report.id}, version {report.version}
          </p>
          <div className="mt-1.5 sm:hidden">
            <ReportStatusBadge status={report.status} />
          </div>
        </div>
      ),
    },
    {
      id: "content",
      header: "Content",
      hideBelow: "lg",
      cell: (report) => <ContentBadge type={report.type} />,
    },
    {
      id: "run",
      header: "Run",
      hideBelow: "md",
      cell: (report) => (
        <Link
          href={runHref(projectId, "results", report.runId)}
          className="font-semibold whitespace-nowrap text-brand hover:underline"
        >
          {report.runId}
        </Link>
      ),
    },
    {
      id: "date",
      header: "Requested",
      hideBelow: "xl",
      cell: (report) => (
        <span className="text-[13px] whitespace-nowrap text-muted">
          {formatDateTime(report.requestedAt)}
        </span>
      ),
    },
    {
      id: "status",
      header: "Status",
      hideBelow: "sm",
      cell: (report) => <ReportStatusBadge status={report.status} />,
    },
    {
      id: "actions",
      header: "Actions",
      align: "right",
      cell: (report) => (
        <IconButton
          label={`Download ${report.name}, version ${report.version}`}
          disabled={report.status !== "ready" || downloading}
          onClick={() => download(report.id)}
          className="disabled:pointer-events-none disabled:opacity-40"
        >
          <Download aria-hidden className="size-4" />
        </IconButton>
      ),
    },
  ];

  return (
    <div className="space-y-4">
      <div className="grid grid-cols-2 gap-3 lg:grid-cols-[minmax(0,1.5fr)_minmax(0,1.2fr)_minmax(0,0.8fr)]">
        <SearchInput
          label="Search reports"
          placeholder="Search by report or run"
          value={search}
          onChange={(value) => {
            setSearch(value);
            setParams({ q: value.trim() || null });
          }}
          className="max-lg:col-span-2"
        />
        <Select
          aria-label="Filter by report type"
          value={type ?? ""}
          onChange={(event) => setParams({ type: event.target.value || null })}
          options={[
            { value: "", label: "All report types" },
            ...REPORT_TYPES.map((value) => ({ value, label: reportTypeLabels[value].label })),
          ]}
        />
        <Select
          aria-label="Filter by run"
          value={runId ?? ""}
          onChange={(event) => setParams({ run: event.target.value || null })}
          options={[
            { value: "", label: "All runs" },
            ...[...new Set([...runIds, ...(runId ? [runId] : [])])].map((id) => ({
              value: id,
              label: id,
            })),
          ]}
        />
      </div>
      <div className="flex min-h-8 items-center justify-between gap-2 text-[13px] text-muted">
        <p role="status">
          {filtered
            ? `${visible.length} of ${pluralize(reports.length, "report")}`
            : pluralize(reports.length, "report")}
        </p>
        {filtered && (
          <Button size="sm" variant="ghost" onClick={clear}>
            Clear filters
          </Button>
        )}
      </div>
      {failure && <InlineError>{failure}</InlineError>}
      {visible.length > 0 && (
        <DataTable
          caption="Generated reports"
          columns={columns}
          rows={visible}
          rowKey={(report) => report.id}
        />
      )}
      {visible.length === 0 && (
        <EmptyState
          icon={SearchX}
          title={emptyRun ? `No reports for ${emptyRun} yet` : "No matching reports"}
          description={
            canReport
              ? "Generate one to keep this run's results as a PDF."
              : emptyRun
                ? "Reports need a completed validation run."
                : "No report matches this search and these filters."
          }
          action={canReport ? generate : <Button onClick={clear}>Clear filters</Button>}
        />
      )}
    </div>
  );
}
