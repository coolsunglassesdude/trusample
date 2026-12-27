import type { ReactNode } from "react";
import { cn } from "@/utils/cn";
import type { Tone } from "@/utils/labels";

const tones: Record<Tone, { badge: string; dot: string }> = {
  green: { badge: "bg-brand-soft text-brand", dot: "bg-brand-accent" },
  amber: { badge: "bg-warning-soft text-warning", dot: "bg-warning" },
  red: { badge: "bg-error-soft text-error", dot: "bg-error" },
  blue: { badge: "bg-info-soft text-info", dot: "bg-info" },
  neutral: { badge: "bg-gray-100 text-gray-600", dot: "bg-gray-400" },
};

export function StatusBadge({ tone, children }: { tone: Tone; children: ReactNode }) {
  return (
    <span
      className={cn(
        "inline-flex items-center gap-1.5 rounded-full px-2.5 py-0.5 text-xs font-semibold whitespace-nowrap",
        tones[tone].badge,
      )}
    >
      <span aria-hidden className={cn("size-1.5 rounded-full", tones[tone].dot)} />
      {children}
    </span>
  );
}
