import type { ReactNode } from "react";
import { cn } from "@/utils/cn";
import { Card } from "./card";

export interface Column<T> {
  id: string;
  header: string;
  cell: (row: T) => ReactNode;
  /** Hide the column below this breakpoint. Keep essentials visible. */
  hideBelow?: "sm" | "md" | "lg" | "xl";
  align?: "right";
}

const hideClass = {
  sm: "hidden sm:table-cell",
  md: "hidden md:table-cell",
  lg: "hidden lg:table-cell",
  xl: "hidden xl:table-cell",
};

interface DataTableProps<T> {
  /** Describes the table for screen readers. */
  caption: string;
  columns: Column<T>[];
  rows: T[];
  rowKey: (row: T) => string;
}

export function DataTable<T>({ caption, columns, rows, rowKey }: DataTableProps<T>) {
  const cellClass = (column: Column<T>) =>
    cn(
      "px-4 first:pl-5 last:pr-5",
      column.hideBelow && hideClass[column.hideBelow],
      column.align === "right" && "text-right tabular-nums",
    );

  return (
    <Card className="overflow-x-auto">
      <table className="w-full border-collapse text-left">
        <caption className="sr-only">{caption}</caption>
        <thead>
          <tr className="border-b border-line bg-subtle">
            {columns.map((column) => (
              <th
                key={column.id}
                scope="col"
                className={cn(
                  "py-2.5 text-xs font-semibold whitespace-nowrap text-muted",
                  cellClass(column),
                )}
              >
                {column.header}
              </th>
            ))}
          </tr>
        </thead>
        <tbody className="divide-y divide-line">
          {rows.map((row) => (
            <tr key={rowKey(row)} className="transition-colors hover:bg-brand-tint/60">
              {columns.map((column) => (
                <td key={column.id} className={cn("py-3 align-middle", cellClass(column))}>
                  {column.cell(row)}
                </td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </Card>
  );
}
