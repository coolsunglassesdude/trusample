import { Section } from "@/components/shared/card";
import { type Column, DataTable } from "@/components/shared/data-table";
import type { ColumnProfile as Profile, DatasetInspection } from "@/types";
import { columnTypeLabels } from "@/utils/labels";

/** What each column contains. Describes the data without judging it. */
export function ColumnProfile({ inspection }: { inspection: DatasetInspection }) {
  const columns: Column<Profile>[] = [
    {
      id: "name",
      header: "Column",
      cell: (column) => <span className="font-semibold break-all">{column.name}</span>,
    },
    { id: "type", header: "Type", cell: (column) => columnTypeLabels[column.type] },
    {
      id: "unit",
      header: "Detected unit",
      hideBelow: "sm",
      cell: (column) => column.unit ?? <span className="text-muted">None found</span>,
    },
    {
      id: "missing",
      header: "Missing",
      align: "right",
      cell: (column) =>
        column.missing === 0 ? (
          <span className="text-muted">0</span>
        ) : (
          <span className="font-semibold text-warning">{column.missing.toLocaleString("en")}</span>
        ),
    },
    {
      id: "unique",
      header: "Unique values",
      align: "right",
      cell: (column) => column.unique.toLocaleString("en"),
    },
  ];
  return (
    <Section id="columns" title="Columns">
      <DataTable
        caption="Column types, units, missing and unique values"
        columns={columns}
        rows={inspection.columns}
        rowKey={(column) => column.name}
      />
      <p className="mt-2 text-[13px] text-muted">
        Units are read from column names. Mixed means a column holds more than one kind of value.
      </p>
    </Section>
  );
}
