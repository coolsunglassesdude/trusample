"use client";

import { useCallback, useSyncExternalStore } from "react";

/** Starts with "trusample.demo.", so leaving or resetting the demo removes it. */
const KEY = "trusample.demo.walkthrough";
const CHANGE_EVENT = "trusample:walkthrough";

export interface WalkthroughPosition {
  /** 0 is the introduction. One more than the number of steps is the end. */
  step: number;
  open: boolean;
}

function subscribe(onChange: () => void) {
  window.addEventListener(CHANGE_EVENT, onChange);
  return () => window.removeEventListener(CHANGE_EVENT, onChange);
}

function parse(stored: string | null): WalkthroughPosition {
  const [step, visibility] = (stored ?? "0").split(" ");
  return { step: Number(step) || 0, open: visibility !== "hidden" };
}

/** How far the visitor is in the walkthrough of this tab's demo. Survives a refresh. */
export function useWalkthroughPosition() {
  const stored = useSyncExternalStore(
    subscribe,
    () => window.sessionStorage.getItem(KEY),
    () => null,
  );
  const setPosition = useCallback(({ step, open }: WalkthroughPosition) => {
    window.sessionStorage.setItem(KEY, open ? String(step) : `${step} hidden`);
    window.dispatchEvent(new Event(CHANGE_EVENT));
  }, []);
  return [parse(stored), setPosition] as const;
}
