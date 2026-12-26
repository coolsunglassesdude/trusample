import type { ColumnProfile, ColumnType, DataRow, DatasetInspection } from "@/types";
import { detectUnit } from "./column-names";

/** SIMULATED BACKEND. Reads and describes tables. It never changes, fills in or drops a value. */

export interface Table {
  columns: string[];
  rows: DataRow[];
}

export const PREVIEW_ROWS = 15;
const MISSING_WORDS = new Set(["na", "n/a", "nan", "null"]);
const NUMBER = /^[+-]?(\d+\.?\d*|\.\d+)(e[+-]?\d+)?$/i;
const ISO_DATE = /^\d{4}-\d{2}-\d{2}([T ].*)?$/;

function detectDelimiter(text: string): string {
  const header = text.split(/\r?\n/, 1)[0];
  const count = (delimiter: string) => header.split(delimiter).length;
  return [",", ";", "\t"].reduce((best, next) => (count(next) > count(best) ? next : best));
}

/** Splits CSV text into cells, keeping quoted delimiters, quotes and line breaks. */
function splitCells(text: string, delimiter: string): string[][] {
  const lines: string[][] = [];
  let line: string[] = [];
  let cell = "";
  let quoted = false;
  for (let index = 0; index < text.length; index += 1) {
    const char = text[index];
    if (quoted) {
      if (char !== '"') cell += char;
      else if (text[index + 1] === '"') {
        cell += '"';
        index += 1;
      } else quoted = false;
    } else if (char === '"' && cell === "") {
      quoted = true;
    } else if (char === delimiter) {
      line.push(cell);
      cell = "";
    } else if (char === "\n") {
      lines.push([...line, cell]);
      line = [];
      cell = "";
    } else if (char !== "\r" || text[index + 1] !== "\n") {
      cell += char;
    }
  }
  if (cell !== "" || line.length > 0) lines.push([...line, cell]);
  return lines;
}

/** Returns null when there is no header with at least one row below it. */
export function parseCsv(source: string): Table | null {
  const text = source.replace(/^\uFEFF/, "");
  const lines = splitCells(text, detectDelimiter(text)).filter(
    (line) => line.length > 1 || line[0].trim() !== "",
  );
  if (lines.length < 2) return null;

  const width = Math.max(...lines.map((line) => line.length));
  const columns: string[] = [];
  for (let index = 0; index < width; index += 1) {
    const base = lines[0][index]?.trim() || `Column ${index + 1}`;
    let name = base;
    for (let copy = 2; columns.includes(name); copy += 1) name = `${base} (${copy})`;
    columns.push(name);
  }
  const rows = lines
    .slice(1)
    .map((line) => columns.map((_, index) => (line[index]?.trim() ? line[index] : null)));
  return { columns, rows };
}

export function toCsv({ columns, rows }: Table): string {
  const quote = (cell: string) => (/[",\r\n]/.test(cell) ? `"${cell.replaceAll('"', '""')}"` : cell);
  return [columns, ...rows]
    .map((row) => row.map((cell) => quote(cell ?? "")).join(","))
    .join("\n");
}

function isMissing(value: string | null): value is null {
  return value === null || MISSING_WORDS.has(value.trim().toLowerCase());
}

function detectType(values: string[]): ColumnType {
  if (values.length === 0) return "empty";
  const numbers = values.filter((value) => NUMBER.test(value.trim())).length;
  const dates = values.filter((value) => ISO_DATE.test(value.trim())).length;
  if (numbers === values.length) return "number";
  if (dates === values.length) return "date";
  return numbers + dates > 0 ? "mixed" : "text";
}

export function inspectTable({ columns, rows }: Table): DatasetInspection {
  const profiles = columns.map((name, index): ColumnProfile => {
    const values = rows.flatMap((row) => {
      const value = row[index];
      return isMissing(value) ? [] : [value as string];
    });
    return {
      name,
      type: detectType(values),
      missing: rows.length - values.length,
      unique: new Set(values).size,
      unit: detectUnit(name),
    };
  });
  return {
    rowCount: rows.length,
    missingValues: profiles.reduce((total, column) => total + column.missing, 0),
    duplicateRows: rows.length - new Set(rows.map((row) => JSON.stringify(row))).size,
    columns: profiles,
    preview: rows.slice(0, PREVIEW_ROWS),
  };
}
