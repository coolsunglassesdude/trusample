"use client";

import { useCallback, useEffect, useEffectEvent, useState } from "react";
import { type ServiceError, toServiceError } from "@/services";

export type Resource<T> = { reload: () => void } & (
  | { status: "loading"; data?: undefined; error?: undefined }
  | { status: "error"; data?: undefined; error: ServiceError }
  | { status: "ready"; data: T; error?: undefined }
);

type Settled<T> = { key: string; data: T } | { key: string; error: ServiceError };

/**
 * Loads data for a screen and tracks loading, error and ready states.
 * `key` identifies the request: a new key loads again, and null loads nothing.
 * `reload` keeps current data on screen, but shows loading again after an error.
 */
export function useResource<T>(key: string | null, load: () => Promise<T>): Resource<T> {
  const [settled, setSettled] = useState<Settled<T> | null>(null);
  const [attempt, setAttempt] = useState(0);
  const runLoad = useEffectEvent(load);

  useEffect(() => {
    if (key === null) return;
    let cancelled = false;
    runLoad().then(
      (data) => {
        if (!cancelled) setSettled({ key, data });
      },
      (error: unknown) => {
        if (!cancelled) setSettled({ key, error: toServiceError(error) });
      },
    );
    return () => {
      cancelled = true;
    };
  }, [key, attempt]);

  const reload = useCallback(() => {
    setSettled((current) => (current && "error" in current ? null : current));
    setAttempt((current) => current + 1);
  }, []);

  if (!settled || settled.key !== key) return { status: "loading", reload };
  if ("error" in settled) return { status: "error", error: settled.error, reload };
  return { status: "ready", data: settled.data, reload };
}
