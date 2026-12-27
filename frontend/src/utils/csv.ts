/** Writes rows as CSV text. Empty cells stay empty. */
export function toCsvText(rows: (string | null)[][]): string {
  const quote = (cell: string) => (/[",\r\n]/.test(cell) ? `"${cell.replaceAll('"', '""')}"` : cell);
  return rows.map((row) => row.map((cell) => quote(cell ?? "")).join(",")).join("\n");
}
