import { CircleCheck, CircleDashed } from "lucide-react";
import { Card } from "@/components/shared/card";
import type { ReadinessItem } from "@/types";
import { readinessLabels } from "@/utils/labels";

export function ReadinessCard({ items }: { items: ReadinessItem[] }) {
  const complete = items.filter((item) => item.complete).length;
  return (
    <Card className="p-5">
      <div className="flex items-baseline justify-between gap-3">
        <h2 className="text-base font-bold">Readiness</h2>
        <p className="text-[13px] font-semibold text-muted tabular-nums">
          {complete} of {items.length}
        </p>
      </div>
      <ul className="mt-3 space-y-3">
        {items.map((item) => {
          const Icon = item.complete ? CircleCheck : CircleDashed;
          return (
            <li key={item.step} className="flex gap-2.5">
              <Icon
                aria-hidden
                className={`mt-0.5 size-4 shrink-0 ${item.complete ? "text-brand-accent" : "text-warning"}`}
              />
              <div className="min-w-0">
                <p className="font-semibold">
                  {readinessLabels[item.step]}
                  <span className="sr-only">{item.complete ? ": done" : ": not done"}</span>
                </p>
                <p className="text-[13px] break-words text-muted">{item.detail}</p>
              </div>
            </li>
          );
        })}
      </ul>
    </Card>
  );
}
