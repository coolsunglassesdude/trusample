"use client";

import { useSearchParams } from "next/navigation";
import { useCallback } from "react";

/** Keeps filters in the URL so refresh, back and shared links preserve them. */
export function useQueryParams() {
  const params = useSearchParams();

  const setParams = useCallback((changes: Record<string, string | null>) => {
    const next = new URLSearchParams(window.location.search);
    for (const [name, value] of Object.entries(changes)) {
      if (value) next.set(name, value);
      else next.delete(name);
    }
    const query = next.toString();
    window.history.replaceState(null, "", query ? `?${query}` : window.location.pathname);
  }, []);

  return [params, setParams] as const;
}

/** Reads a parameter only if it is one of the allowed values. */
export function parseOption<T extends string>(
  value: string | null,
  options: readonly T[],
): T | null {
  return options.find((option) => option === value) ?? null;
}
