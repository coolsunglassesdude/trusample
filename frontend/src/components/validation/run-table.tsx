import Link from "next/link";
import { StatusBadge } from "@/components/shared/badge";
import { type Column, DataTable } from "@/components/shared/data-table";
import { FindingCountList } from "@/components/shared/severity";
import { runHref } from "@/navigation/routes";
import type { ValidationRunSummary } from "@/types";
import { formatRelative } from "@/utils/format";
import { runStatusLabels } from "@/utils/labels";

type RunScreen = "results" | "explanations";

function RunTitle({
  run,
  showProject,
  screen,
}: {
  run: ValidationRunSummary;
  showProject: boolean;
  screen: RunScreen;
}) {
  const title = `${run.dataset.name} v${run.dataset.version}`;
  const href = runHref(run.projectId, screen, run.id);
  return (
    <div className="min-w-40">
      {href ? (
        <Link href={href} className="font-bold hover:text-brand hover:underline">
          {title}
        </Link>
      ) : (
        <span className="font-bold">{title}</span>
      )}
      <p className="text-[13px] text-muted">
        {showProject ? `${run.id}, ${run.projectName}` : run.id}
      </p>
    </div>
  );
}

interface RunTableProps {
  runs: ValidationRunSummary[];
  /** Describes the table for screen readers. */
  caption?: string;
  showProject?: boolean;
  /** Where a run opens. */
  screen?: RunScreen;
}

export function RunTable({
  runs,
  caption = "Recent validation runs",
  showProject = false,
  screen = "results",
}: RunTableProps) {
  const columns: Column<ValidationRunSummary>[] = [
    {
      id: "run",
      header: "Dataset and run",
      cell: (run) => <RunTitle run={run} showProject={showProject} screen={screen} />,
    },
    {
      id: "findings",
      header: "Findings",
      hideBelow: "sm",
      cell: (run) =>
        run.findingCounts ? (
          <FindingCountList counts={run.findingCounts} />
        ) : (
          <span className="text-muted">None recorded</span>
        ),
    },
    {
      id: "status",
      header: "Status",
      cell: (run) => {
        const status = runStatusLabels[run.status];
        return <StatusBadge tone={status.tone}>{status.label}</StatusBadge>;
      },
    },
    {
      id: "started",
      header: "Started",
      hideBelow: "md",
      cell: (run) => (
        <span className="whitespace-nowrap text-muted">{formatRelative(run.startedAt)}</span>
      ),
    },
  ];
  return (
    <DataTable
      caption={caption}
      columns={columns}
      rows={runs}
      rowKey={(run) => run.id}
    />
  );
}
