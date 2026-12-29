import { Card } from "@/components/shared/card";
import type { DataRow } from "@/types";
import { cn } from "@/utils/cn";

interface DataGridProps {
  /** Describes the table for screen readers. */
  caption: string;
  columns: string[];
  rows: DataRow[];
  /** Number shown beside the first row, counted from 1. */
  firstRow?: number;
  /** Numbers for rows that do not follow each other. Replaces `firstRow`. */
  rowNumbers?: number[];
  /** Name of the column to mark. */
  highlight?: string | null;
}

/** The server cuts longer texts, and ends them with "…". */
const MAX_TEXT_LENGTH = 500;

function isCut(value: DataRow[number]): boolean {
  return value !== null && value.length > MAX_TEXT_LENGTH && value.endsWith("…");
}

/** Read-only cells, shown as they are in the file. */
export function DataGrid({
  caption,
  columns,
  rows,
  firstRow = 1,
  rowNumbers,
  highlight,
}: DataGridProps) {
  const numberOf = (index: number) => rowNumbers?.[index] ?? firstRow + index;
  return (
    <Card className="overflow-hidden">
      {/* Focusable so that keyboard users can scroll wide tables. */}
      <div role="region" aria-label={caption} tabIndex={0} className="overflow-x-auto focus-visible:-outline-offset-2">
        <table className="w-full border-collapse text-left tabular-nums">
          <caption className="sr-only">{caption}</caption>
          <thead>
            <tr className="border-b border-line bg-subtle text-xs font-semibold text-muted">
              <th scope="col" className="w-12 py-2.5 pr-3 pl-4 text-right font-semibold">
                Row
              </th>
              {columns.map((column) => (
                <th
                  key={column}
                  scope="col"
                  className={cn(
                    "px-3 py-2.5 font-semibold whitespace-nowrap",
                    column === highlight && "bg-brand-soft text-brand",
                  )}
                >
                  {column}
                </th>
              ))}
            </tr>
          </thead>
          <tbody className="divide-y divide-line">
            {rows.map((row, index) => (
              <tr key={numberOf(index)}>
                <th scope="row" className="py-1.5 pr-3 pl-4 text-right text-xs font-normal text-muted">
                  {numberOf(index)}
                </th>
                {row.map((value, cell) => (
                  <td
                    key={columns[cell]}
                    className={cn(
                      "px-3 py-1.5 whitespace-nowrap",
                      columns[cell] === highlight && "bg-brand-tint font-semibold",
                    )}
                  >
                    {value ?? (
                      <span className="rounded bg-warning-soft px-1.5 py-0.5 text-xs font-semibold text-warning">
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
      {rows.some((row) => row.some(isCut)) && (
        <p className="border-t border-line px-4 py-2.5 text-[13px] text-muted">
          Texts of more than {MAX_TEXT_LENGTH} characters are shortened here and end with “…”. The
          checks and the original file have the whole text.
        </p>
      )}
    </Card>
  );
}
