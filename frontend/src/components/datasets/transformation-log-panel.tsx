import { CircleSlash, Cog, type LucideIcon, UserRoundCheck } from "lucide-react";
import { DetailPanel } from "@/components/shared/dialog";
import type { PreparationEntry, PreparationKind } from "@/types";
import { formatDateTime } from "@/utils/format";
import { preparationKindLabels } from "@/utils/labels";

const icons: Record<PreparationKind, LucideIcon> = {
  system: Cog,
  researcher: UserRoundCheck,
  not_performed: CircleSlash,
};

interface TransformationLogPanelProps {
  open: boolean;
  onClose: () => void;
  entries: PreparationEntry[];
}

export function TransformationLogPanel({ open, onClose, entries }: TransformationLogPanelProps) {
  return (
    <DetailPanel
      open={open}
      onClose={onClose}
      title="Transformation Log"
      description={
        <p className="text-muted">
          Every preparation step in order, including steps that were deliberately not taken.
        </p>
      }
    >
      {entries.length === 0 ? (
        <p className="text-muted">Nothing has been recorded for this version yet.</p>
      ) : (
        <ol className="space-y-4">
          {entries.map((entry) => {
            const Icon = icons[entry.kind];
            return (
              <li key={entry.id} className="flex gap-3">
                <Icon
                  aria-hidden
                  className={`mt-0.5 size-4 shrink-0 ${entry.kind === "researcher" ? "text-brand-accent" : "text-muted"}`}
                />
                <div className="min-w-0">
                  <p className="font-semibold break-words">{entry.description}</p>
                  <p className="mt-0.5 text-xs text-muted">
                    {preparationKindLabels[entry.kind]},{" "}
                    <time dateTime={entry.occurredAt}>{formatDateTime(entry.occurredAt)}</time>
                  </p>
                </div>
              </li>
            );
          })}
        </ol>
      )}
    </DetailPanel>
  );
}
