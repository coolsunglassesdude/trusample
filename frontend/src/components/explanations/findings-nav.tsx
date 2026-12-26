import { SeverityIcon } from "@/components/shared/severity";
import type { Finding, FindingExplanations } from "@/types";
import { cn } from "@/utils/cn";
import { explanationStatusLabels, reviewStatusLabels, severityLabels } from "@/utils/labels";

interface FindingsNavProps {
  findings: Finding[];
  explanations: FindingExplanations[];
  selectedId: string;
  onSelect: (findingId: string) => void;
}

/** The findings of the run, in the order Python reported them. */
export function FindingsNav({ findings, explanations, selectedId, onSelect }: FindingsNavProps) {
  return (
    <nav aria-label="Findings">
      <h2 className="mb-3 text-base font-bold">Findings</h2>
      <ul className="max-h-72 divide-y divide-line overflow-y-auto rounded-xl border border-line shadow-xs lg:max-h-[calc(100dvh-9rem)]">
        {findings.map((finding, index) => {
          const selected = finding.id === selectedId;
          const { status } = explanations[index];
          return (
            <li key={finding.id}>
              <button
                type="button"
                aria-current={selected ? "true" : undefined}
                onClick={() => onSelect(finding.id)}
                className={cn(
                  "flex w-full gap-2.5 px-3.5 py-3 text-left transition-colors focus-visible:-outline-offset-2",
                  selected ? "bg-brand-soft" : "hover:bg-subtle",
                )}
              >
                <span className="mt-0.5">
                  <SeverityIcon severity={finding.severity} />
                </span>
                <span className="min-w-0">
                  <span className="block leading-snug font-semibold">
                    <span className="sr-only">{severityLabels[finding.severity].label}: </span>
                    {finding.title}
                  </span>
                  <span className={cn("mt-1 block text-xs", selected ? "text-gray-600" : "text-muted")}>
                    Explanation:{" "}
                    <span className={cn("font-semibold", status === "failed" && "text-error")}>
                      {explanationStatusLabels[status].label}
                    </span>
                    <br />
                    Your review:{" "}
                    <span className="font-semibold">
                      {reviewStatusLabels[finding.reviewStatus].label}
                    </span>
                  </span>
                </span>
              </button>
            </li>
          );
        })}
      </ul>
    </nav>
  );
}
