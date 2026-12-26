"use client";

import { Download, LoaderCircle, RotateCw } from "lucide-react";
import Link from "next/link";
import type { ReactNode } from "react";
import { Button } from "@/components/shared/button";
import { DetailPanel } from "@/components/shared/dialog";
import {
  ErrorState,
  InlineError,
  LoadingRegion,
  Skeleton,
  StaleNotice,
} from "@/components/shared/states";
import { usePolling } from "@/hooks/use-polling";
import { useResource } from "@/hooks/use-resource";
import { datasetHref, documentHref, runHref } from "@/navigation/routes";
import { ServiceError, services } from "@/services";
import type { ReportDetails, ReportSummary, ReportType } from "@/types";
import { formatBytes, formatDateTime } from "@/utils/format";
import { reportTypeLabels } from "@/utils/labels";
import { ContentBadge, ReportStatusBadge } from "./report-badges";
import { ReportPreview } from "./report-preview";
import { useReportDownload } from "./use-report-download";

interface ReportPanelProps {
  projectId: string;
  reportId: string | null;
  onClose: () => void;
  /** Opens the generate dialog for the same run and type. */
  onGenerateAgain: (report: ReportSummary) => void;
}

export function ReportPanel({ projectId, reportId, onClose, onGenerateAgain }: ReportPanelProps) {
  const report = useResource(reportId && `report:${reportId}`, () =>
    services.reports.get(reportId ?? ""),
  );
  usePolling(report.data?.status === "generating", report.reload);
  const { download, downloading, failure } = useReportDownload();
  const data = report.data?.projectId === projectId ? report.data : undefined;
  const error =
    report.data && !data
      ? new ServiceError("not_found", "This report does not exist in this project.")
      : report.error;

  return (
    <DetailPanel
      open={reportId !== null}
      onClose={onClose}
      wide
      title={data?.name ?? "Report"}
      description={
        data && (
          <div className="flex flex-wrap gap-2">
            <ReportStatusBadge status={data.status} />
            <ContentBadge type={data.type} />
          </div>
        )
      }
      footer={
        data && (
          <div className="space-y-3">
            {failure && <InlineError>{failure}</InlineError>}
            <div className="flex flex-wrap justify-end gap-2">
              <Button
                disabled={data.status === "generating"}
                onClick={() => onGenerateAgain(data)}
              >
                <RotateCw aria-hidden className="size-4" />
                Generate New Version
              </Button>
              <Button
                variant="primary"
                busy={downloading}
                disabled={data.status !== "ready"}
                onClick={() => download(data.id)}
              >
                {!downloading && <Download aria-hidden className="size-4" />}
                Download Report
              </Button>
            </div>
          </div>
        )
      }
    >
      {error && <ErrorState error={error} onRetry={report.reload} />}
      {!error && !data && (
        <LoadingRegion label="Loading report">
          <Skeleton className="h-40" />
          <Skeleton className="h-80" />
        </LoadingRegion>
      )}
      {data && (
        <div className="space-y-6">
          {report.stale && <StaleNotice onRetry={report.reload} />}
          {data.status === "generating" && (
            <p
              role="status"
              className="flex items-center gap-2 rounded-lg border border-info-line bg-info-soft px-3 py-2 text-info"
            >
              <LoaderCircle aria-hidden className="size-4 shrink-0 motion-safe:animate-spin" />
              Writing the report. This page updates by itself.
            </p>
          )}
          {data.failureReason && (
            <InlineError>{data.failureReason} Generate a new version to try again.</InlineError>
          )}
          <ReportFacts projectId={projectId} report={data} />
          {data.status === "ready" && (
            <>
              <section aria-labelledby="report-summary">
                <h3 id="report-summary" className="font-bold">
                  Summary
                </h3>
                <p className="mt-1">{data.summary}</p>
              </section>
              <section aria-labelledby="report-preview">
                <h3 id="report-preview" className="font-bold">
                  Preview
                </h3>
                <p className="mt-0.5 mb-2 text-[13px] text-muted">
                  The same content as the PDF, as it was when the report was generated.
                </p>
                <ReportPreview name={data.name} sections={data.sections} />
              </section>
            </>
          )}
        </div>
      )}
    </DetailPanel>
  );
}

function ReportFacts({ projectId, report }: { projectId: string; report: ReportDetails }) {
  const { dataset, methodology } = report;
  const link = (href: string, text: string) => (
    <Link href={href} className="text-brand hover:underline">
      {text}
    </Link>
  );
  const facts: [label: string, value: ReactNode][] = [
    ["Type", typeLabel(report.type)],
    ["Report version", `${report.version} (${report.id})`],
    [
      "Dataset",
      link(
        datasetHref(projectId, dataset.datasetId, dataset.version),
        `${dataset.name} v${dataset.version}`,
      ),
    ],
    [
      "Methodology",
      methodology
        ? link(
            documentHref(projectId, methodology.documentId),
            `${methodology.filename} v${methodology.version}`,
          )
        : "Not used",
    ],
    ["Validation run", link(runHref(projectId, "results", report.runId), report.runId)],
    ["Generated", report.completedAt ? formatDateTime(report.completedAt) : "Not yet"],
    ["File size", report.sizeBytes === null ? "Not available" : formatBytes(report.sizeBytes)],
  ];
  return (
    <dl className="grid gap-x-8 gap-y-3 sm:grid-cols-2">
      {facts.map(([label, value]) => (
        <div key={label}>
          <dt className="text-[13px] text-muted">{label}</dt>
          <dd className="font-semibold wrap-anywhere">{value}</dd>
        </div>
      ))}
    </dl>
  );
}

const typeLabel = (type: ReportType) => `${reportTypeLabels[type].label} (PDF)`;
