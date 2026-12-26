import { cn } from "@/utils/cn";

export interface Stat {
  label: string;
  /** Text is for facts that are not a count, such as a date. */
  value: number | string;
  hint?: string;
}

/** Four headline facts in one ruled strip. */
export function StatStrip({ label, stats }: { label: string; stats: Stat[] }) {
  return (
    <dl
      aria-label={label}
      className="grid grid-cols-2 gap-px overflow-hidden rounded-xl border border-line bg-line shadow-xs lg:grid-cols-4"
    >
      {stats.map((stat) => (
        <div key={stat.label} className="flex flex-col bg-white px-4 py-4 sm:px-5">
          <dt className="text-[13px] font-semibold text-muted">{stat.label}</dt>
          <dd
            className={cn(
              "mt-1 font-bold tabular-nums",
              typeof stat.value === "number" ? "text-2xl" : "text-lg/8 sm:text-2xl",
            )}
          >
            {typeof stat.value === "number" ? stat.value.toLocaleString("en") : stat.value}
          </dd>
          {stat.hint && <dd className="mt-0.5 text-xs text-muted">{stat.hint}</dd>}
        </div>
      ))}
    </dl>
  );
}
