export interface Stat {
  label: string;
  value: number;
  hint?: string;
}

/** Four headline numbers in one ruled strip. */
export function StatStrip({ label, stats }: { label: string; stats: Stat[] }) {
  return (
    <dl
      aria-label={label}
      className="grid grid-cols-2 gap-px overflow-hidden rounded-xl border border-line bg-line shadow-xs lg:grid-cols-4"
    >
      {stats.map((stat) => (
        <div key={stat.label} className="flex flex-col bg-white px-4 py-4 sm:px-5">
          <dt className="text-[13px] font-semibold text-muted">{stat.label}</dt>
          <dd className="mt-1 text-2xl font-bold tabular-nums">
            {stat.value.toLocaleString("en")}
          </dd>
          {stat.hint && <dd className="mt-0.5 text-xs text-muted">{stat.hint}</dd>}
        </div>
      ))}
    </dl>
  );
}
