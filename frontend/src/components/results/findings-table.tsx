import { StatusBadge } from "@/components/shared/badge";
import { type Column, DataTable } from "@/components/shared/data-table";
import { SeverityBadge } from "@/components/shared/severity";
import type { Finding } from "@/types";
import { checkLabels, engineLabels, reviewStatusLabels } from "@/utils/labels";
import { describeArea } from "./finding-facts";

interface FindingsTableProps {
  findings: Finding[];
  onOpen: (findingId: string) => void;
}

export function FindingsTable({ findings, onOpen }: FindingsTableProps) {
  const columns: Column<Finding>[] = [
    {
      id: "severity",
      header: "Severity",
      cell: (finding) => <SeverityBadge severity={finding.severity} />,
    },
    {
      id: "finding",
      header: "Finding",
      cell: (finding) => (
        <div className="min-w-44">
          <button
            type="button"
            data-tour={`finding-${finding.id}`}
            onClick={() => onOpen(finding.id)}
            className="text-left font-bold hover:text-brand hover:underline"
          >
            {finding.title}
          </button>
          <p className="mt-0.5 hidden max-w-xl text-[13px] text-muted sm:block">
            {finding.description}
          </p>
          <p className="mt-0.5 text-[13px] text-muted sm:hidden">
            {reviewStatusLabels[finding.reviewStatus].label}
          </p>
        </div>
      ),
    },
    {
      id: "source",
      header: "Source",
      hideBelow: "lg",
      cell: (finding) => (
        <div className="min-w-44 text-[13px]">
          <p>{engineLabels[finding.engine]}</p>
          <p className="text-muted">{checkLabels[finding.check]}</p>
        </div>
      ),
    },
    {
      id: "area",
      header: "Affected area",
      hideBelow: "md",
      cell: (finding) => <span className="text-[13px] break-words">{describeArea(finding)}</span>,
    },
    {
      id: "review",
      header: "Your review",
      hideBelow: "sm",
      cell: (finding) => {
        const status = reviewStatusLabels[finding.reviewStatus];
        return <StatusBadge tone={status.tone}>{status.label}</StatusBadge>;
      },
    },
  ];
  return (
    <DataTable
      caption="Findings of this run"
      columns={columns}
      rows={findings}
      rowKey={(finding) => finding.id}
    />
  );
}
