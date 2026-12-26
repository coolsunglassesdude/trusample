import { CircleAlert, CircleHelp, Info, type LucideIcon, TriangleAlert } from "lucide-react";
import { SEVERITIES, type FindingCounts, type Severity } from "@/types";
import { cn } from "@/utils/cn";
import { severityLabels } from "@/utils/labels";

/** Icon and colour always travel together, so severity never depends on colour alone. */
const severityStyle: Record<Severity, { icon: LucideIcon; className: string }> = {
  error: { icon: CircleAlert, className: "text-error" },
  warning: { icon: TriangleAlert, className: "text-warning" },
  information: { icon: Info, className: "text-info" },
  needs_review: { icon: CircleHelp, className: "text-muted" },
};

export function SeverityIcon({ severity }: { severity: Severity }) {
  const { icon: Icon, className } = severityStyle[severity];
  return <Icon aria-hidden className={cn("size-4 shrink-0", className)} />;
}

/** A finding's severity in words, exactly as Python recorded it. */
export function SeverityBadge({ severity }: { severity: Severity }) {
  return (
    <span className="inline-flex items-center gap-1.5 font-semibold whitespace-nowrap">
      <SeverityIcon severity={severity} />
      {severityLabels[severity].label}
    </span>
  );
}

/** Compact per-severity counts for tables and lists. */
export function FindingCountList({ counts }: { counts: FindingCounts }) {
  return (
    <ul className="flex items-center gap-3">
      {SEVERITIES.map((severity) => (
        <li
          key={severity}
          title={severityLabels[severity].plural}
          className={cn(
            "flex items-center gap-1 font-semibold tabular-nums",
            counts[severity] === 0 && "opacity-40",
          )}
        >
          <SeverityIcon severity={severity} />
          <span className="sr-only">{severityLabels[severity].plural}: </span>
          {counts[severity]}
        </li>
      ))}
    </ul>
  );
}
