import type { ColumnMapping } from "@/types";

/** SIMULATED BACKEND. Compares column names with methodology variables. */

/** Endings that name a unit, longest first so "kg ha" wins over "ha". */
const UNITS: [ending: string, unit: string][] = [
  ["kg ha", "kg/ha"],
  ["t ha", "t/ha"],
  ["mg kg", "mg/kg"],
  ["mg l", "mg/L"],
  ["g l", "g/L"],
  ["percent", "%"],
  ["pct", "%"],
  ["%", "%"],
  ["psu", "PSU"],
  ["ntu", "NTU"],
  ["mm", "mm"],
  ["cm", "cm"],
  ["kg", "kg"],
  ["mg", "mg"],
  ["ml", "mL"],
  ["g", "g"],
];

function simplify(name: string): string {
  return name
    .toLowerCase()
    .replace(/[^\p{L}\p{N}%]+/gu, " ")
    .trim();
}

function findUnit(simple: string) {
  return UNITS.find(([ending]) => simple.endsWith(` ${ending}`));
}

export function detectUnit(name: string): string | null {
  return findUnit(simplify(name))?.[1] ?? null;
}

/** The words of a name in lower case, without its unit. */
export function toWords(name: string): string[] {
  const simple = simplify(name);
  const unit = findUnit(simple);
  return (unit ? simple.slice(0, -unit[0].length - 1) : simple).split(" ");
}

/** Reads "Plot, block and grain yield" as three variables. */
export function listVariables(statement: string): string[] {
  const names = statement
    .replace(/\.\s*$/, "")
    .split(/[,;\n]|\band\b/i)
    .map((name) => name.trim())
    .filter(Boolean)
    .map((name) => name[0].toUpperCase() + name.slice(1));
  return [...new Set(names)];
}

/**
 * Proposes a variable for each column the researcher has not decided on. Identical names are
 * suggested. Names that only share a word need review. Each variable is proposed once.
 */
export function proposeMappings(
  columns: string[],
  variables: string[],
  decided: ReadonlyMap<string, string | null>,
): ColumnMapping[] {
  const taken = new Set(decided.values());
  const proposals = new Map<string, ColumnMapping>();
  const propose = (
    status: "suggested" | "needs_review",
    matches: (column: string[], variable: string[]) => boolean,
  ) => {
    for (const column of columns) {
      if (decided.has(column) || proposals.has(column)) continue;
      const variable = variables.find(
        (item) => !taken.has(item) && matches(toWords(column), toWords(item)),
      );
      if (!variable) continue;
      taken.add(variable);
      proposals.set(column, { column, variable, status });
    }
  };
  propose("suggested", (column, variable) => column.join(" ") === variable.join(" "));
  propose("needs_review", (column, variable) => column.some((word) => variable.includes(word)));

  return columns.map((column) => {
    const variable = decided.get(column);
    if (variable) return { column, variable, status: "confirmed" };
    return proposals.get(column) ?? { column, variable: null, status: "unmapped" };
  });
}
