"use client";

import { useSyncExternalStore } from "react";
import { demoMode } from "@/services";

/**
 * The demo starts and ends on pages of its own, never while an app screen is open. Only the
 * browser's Back button can bring back a page it kept in memory from before that, still showing
 * the old mode and data, so such a page is loaded again.
 */
function subscribe(): () => void {
  const shown = demoMode.session();
  const reloadIfOutdated = (event: PageTransitionEvent) => {
    if (event.persisted && demoMode.session() !== shown) window.location.reload();
  };
  window.addEventListener("pageshow", reloadIfOutdated);
  return () => window.removeEventListener("pageshow", reloadIfOutdated);
}

/** Null while a page is first rendered, because only the browser knows the mode of its tab. */
export function useDemoMode(): boolean | null {
  return useSyncExternalStore<boolean | null>(subscribe, demoMode.isActive, () => null);
}
