import { Card } from "@/components/shared/card";
import type { DataRow } from "@/types";

interface DataGridProps {
  /** Describes the table for screen readers. */
  caption: string;
  columns: string[];
  rows: DataRow[];
  /** Number shown beside the first row, counted from 1. */
  firstRow?: number;
}

/** Read-only cells, shown exactly as they are in the file. */
export function DataGrid({ caption, columns, rows, firstRow = 1 }: DataGridProps) {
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
                <th key={column} scope="col" className="px-3 py-2.5 font-semibold whitespace-nowrap">
                  {column}
                </th>
              ))}
            </tr>
          </thead>
          <tbody className="divide-y divide-line">
            {rows.map((row, index) => (
              <tr key={firstRow + index}>
                <th scope="row" className="py-1.5 pr-3 pl-4 text-right text-xs font-normal text-muted">
                  {firstRow + index}
                </th>
                {row.map((value, cell) => (
                  <td key={columns[cell]} className="px-3 py-1.5 whitespace-nowrap">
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
    </Card>
  );
}
