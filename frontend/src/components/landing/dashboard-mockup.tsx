import { ChevronRight, FlaskConical } from "lucide-react";
import type { CSSProperties } from "react";
import { StatusBadge } from "@/components/shared/badge";
import { Logo } from "@/components/shared/logo";
import { SeverityBadge } from "@/components/shared/severity";
import { projectNav } from "@/navigation/routes";
import { cn } from "@/utils/cn";
import { pluralize } from "@/utils/format";
import { checkLabels } from "@/utils/labels";
import type { ValidationCheck } from "@/types";
import { delay } from "./delay";

/*
 * A picture of Dataset Overview, not a working screen. Every value is copied from the app's own
 * sample dataset "Grain Yield by Plot" v2 and its validation run VR-0008.
 */

const stats = [
  { label: "Rows", value: 20 },
  { label: "Columns", value: 6 },
  { label: "Missing values", value: 1 },
  { label: "Duplicate rows", value: 0 },
];

const columns = ["plot", "nitrogen_rate_kg_ha", "grain_yield_t_ha", "grain_moisture_pct"];
const rows = [
  ["5", "240", "7.62", "13.7"],
  ["6", "0", "4.46", "13.8"],
  ["7", "60", null, "13.9"],
  ["8", "120", "7.16", "14.5"],
  ["9", "180", "7.59", "14.2"],
];

const checks: { check: ValidationCheck; findings: number }[] = [
  { check: "missing_data", findings: 1 },
  { check: "duplicate_records", findings: 0 },
  { check: "expected_ranges", findings: 1 },
  { check: "measurement_units", findings: 0 },
];

const CHECKS_START = 1100;

function Count({ value, after }: { value: number; after: number }) {
  return (
    <span
      className="landing-count"
      style={{ "--landing-count": value, ...delay(after) } as CSSProperties}
    />
  );
}

export function DashboardMockup() {
  return (
    <div
      role="img"
      aria-label="TruSample's Dataset Overview showing a sample dataset, Grain Yield by Plot: 20 rows, 6 columns, 1 missing value and no duplicate rows. All 11 validation checks are completed, and one warning says that grain yield is missing in 1 row."
      className="relative text-left select-none"
    >
      <div className="landing-enter @container overflow-hidden rounded-2xl border border-line bg-white shadow-2xl shadow-brand/15">
        <div className="flex">
          <NavigationRail />
          <div className="min-w-0 flex-1">
            <div className="flex h-11 items-center justify-between gap-3 border-b border-line px-4">
              <p className="flex min-w-0 items-center gap-1.5 text-xs text-muted">
                <span className="truncate @max-md:hidden">Winter Wheat Nitrogen Response</span>
                <ChevronRight className="size-3 shrink-0 @max-md:hidden" />
                <span className="font-semibold whitespace-nowrap text-ink">Dataset Overview</span>
              </p>
              <span className="inline-flex shrink-0 items-center gap-1.5 rounded-full border border-warning-line bg-warning-soft px-2.5 py-0.5 text-[11px] font-semibold text-warning">
                <FlaskConical className="size-3" />
                Sample data
              </span>
            </div>
            <div className="space-y-4 p-4 pb-20 @xl:p-5 @xl:pb-20">
              <div>
                <p className="flex flex-wrap items-center gap-2 text-lg font-extrabold tracking-tight">
                  Grain Yield by Plot
                  <StatusBadge tone="green">Completed</StatusBadge>
                </p>
                <p className="mt-0.5 truncate text-xs text-muted">
                  grain_yield_plots_rev.csv, version 2
                </p>
              </div>
              <Statistics />
              <div className="grid gap-4 @xl:grid-cols-[minmax(0,1fr)_14.5rem]">
                <Preview />
                <Checks />
              </div>
            </div>
          </div>
        </div>
      </div>
      <Finding />
    </div>
  );
}

function NavigationRail() {
  return (
    <div className="flex w-12 shrink-0 flex-col items-center gap-1 border-r border-line pb-4 @max-md:hidden">
      <span className="mb-2 flex h-11 w-full items-center justify-center border-b border-line">
        <Logo symbolOnly className="h-7" />
      </span>
      {projectNav.map(({ screen, icon: Icon }) => (
        <span
          key={screen}
          className={cn(
            "flex size-8 items-center justify-center rounded-lg",
            screen === "datasets" ? "bg-brand-soft text-brand" : "text-gray-500",
          )}
        >
          <Icon className="size-4" strokeWidth={1.9} />
        </span>
      ))}
    </div>
  );
}

function Statistics() {
  return (
    <div
      className="landing-enter grid grid-cols-2 gap-px overflow-hidden rounded-xl border border-line bg-line shadow-xs @lg:grid-cols-4"
      style={delay(250)}
    >
      {stats.map((stat, index) => (
        <div key={stat.label} className="bg-white px-3 py-2.5">
          <p className="truncate text-[11px] font-semibold text-muted">{stat.label}</p>
          <p className="text-xl font-bold tabular-nums">
            <Count value={stat.value} after={500 + index * 120} />
          </p>
        </div>
      ))}
    </div>
  );
}

function Preview() {
  return (
    <div className="landing-enter min-w-0" style={delay(400)}>
      <p className="mb-2 text-[13px] font-bold">Data preview</p>
      <div className="overflow-hidden rounded-xl border border-line shadow-xs">
        <table className="w-full text-[11px]">
          <thead>
            <tr className="border-b border-line bg-subtle text-left text-muted">
              {columns.map((column) => (
                <th key={column} className="px-2.5 py-2 font-semibold last:@max-3xl:hidden">
                  {column}
                </th>
              ))}
            </tr>
          </thead>
          <tbody className="divide-y divide-line tabular-nums">
            {rows.map((row) => (
              <tr key={row[0]}>
                {row.map((value, index) => (
                  <td key={columns[index]} className="h-8 px-2.5 last:@max-3xl:hidden">
                    {value ?? (
                      <span className="rounded bg-warning-soft px-1.5 py-0.5 font-semibold text-warning">
                        Missing
                      </span>
                    )}
                  </td>
                ))}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  );
}

function Checks() {
  return (
    <div className="landing-enter min-w-0" style={delay(550)}>
      <p className="mb-2 text-[13px] font-bold">Validation</p>
      <div className="rounded-xl border border-line p-3 shadow-xs">
        <p className="text-[11px] font-semibold text-muted">
          <Count value={11} after={CHECKS_START} /> of 11 checks completed
        </p>
        <div className="mt-2 h-1.5 overflow-hidden rounded-full bg-gray-100">
          <div
            className="landing-grow h-full rounded-full bg-brand-accent"
            style={delay(CHECKS_START - 200)}
          />
        </div>
        <ul className="mt-3 space-y-2.5">
          {checks.map(({ check, findings }, index) => {
            const done = delay(CHECKS_START + 250 + index * 380);
            return (
              <li key={check} className="flex items-center justify-between gap-2 text-[11px]">
                <span className="truncate font-semibold">{checkLabels[check]}</span>
                <span className="grid justify-items-end *:[grid-area:1/1]">
                  <span className="landing-status-before" style={done}>
                    <StatusBadge tone="blue">Running</StatusBadge>
                  </span>
                  <span className="landing-status-after" style={done}>
                    <StatusBadge tone={findings ? "amber" : "green"}>
                      {pluralize(findings, "finding")}
                    </StatusBadge>
                  </span>
                </span>
              </li>
            );
          })}
        </ul>
      </div>
    </div>
  );
}

function Finding() {
  return (
    <div
      className="landing-enter relative -mt-14 ml-4 w-[min(20rem,calc(100%-2rem))] rounded-xl border border-line bg-white p-4 text-[13px] shadow-xl shadow-brand/15 lg:-ml-6"
      style={delay(CHECKS_START + 700)}
    >
      <SeverityBadge severity="warning" />
      <p className="mt-1.5 font-bold">Grain yield is missing in 1 row</p>
      <p className="mt-0.5 text-xs text-muted">1 row of 20 has no value for grain_yield_t_ha.</p>
    </div>
  );
}
