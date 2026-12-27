"use client";

import { useEffect, useEffectEvent } from "react";

const INTERVAL_MS = 1500;

/** Calls `refresh` repeatedly while the backend still has work in progress. */
export function usePolling(active: boolean, refresh: () => void) {
  const onTick = useEffectEvent(refresh);
  useEffect(() => {
    if (!active) return;
    const timer = setInterval(() => onTick(), INTERVAL_MS);
    return () => clearInterval(timer);
  }, [active]);
}
