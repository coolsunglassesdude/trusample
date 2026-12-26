import { StatusBadge } from "@/components/shared/badge";
import type { ResearchDocument } from "@/types";
import { documentStatusLabels } from "@/utils/labels";

/** Verified methodology is labelled as such, because that is what unlocks strict validation. */
export function DocumentStatusBadge({ document }: { document: ResearchDocument }) {
  if (document.verified) return <StatusBadge tone="green">Verified</StatusBadge>;
  const status = documentStatusLabels[document.status];
  return <StatusBadge tone={status.tone}>{status.label}</StatusBadge>;
}
