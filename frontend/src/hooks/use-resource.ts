"use client";

import { useCallback, useEffect, useEffectEvent, useState } from "react";
import { type ServiceError, toServiceError } from "@/services";

export type Resource<T> = {
  reload: () => void;
  /** Shows a newer copy that an action has already returned. */
  replace: (data: T) => void;
} & (
  | { status: "loading"; data?: undefined; error?: undefined; stale?: undefined }
  | { status: "error"; data?: undefined; error: ServiceError; stale?: undefined }
  | { status: "ready"; data: T; error?: undefined; stale: boolean }
);

/** Holds data, an error, or both when a refresh of existing data failed. */
interface Settled<T> {
  key: string;
  data?: { value: T };
  error?: ServiceError;
}

/**
 * Loads data for a screen and tracks loading, error and ready states.
 * `key` identifies the request: a new key loads again, and null loads nothing.
 * `reload` keeps current data on screen. If it fails, that data stays and is marked stale.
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
        if (!cancelled) setSettled({ key, data: { value: data } });
      },
      (error: unknown) => {
        if (cancelled) return;
        setSettled((current) => ({
          key,
          data: current?.key === key ? current.data : undefined,
          error: toServiceError(error),
        }));
      },
    );
    return () => {
      cancelled = true;
    };
  }, [key, attempt]);

  const reload = useCallback(() => {
    setSettled((current) => (current?.data ? current : null));
    setAttempt((current) => current + 1);
  }, []);

  const replace = useCallback(
    (data: T) => {
      if (key !== null) setSettled({ key, data: { value: data } });
    },
    [key],
  );

  const actions = { reload, replace };
  if (settled?.key !== key || !settled) return { status: "loading", ...actions };
  if (settled.data) {
    const stale = settled.error !== undefined;
    return { status: "ready", data: settled.data.value, stale, ...actions };
  }
  if (settled.error) return { status: "error", error: settled.error, ...actions };
  return { status: "loading", ...actions };
}
