import { ServiceError } from "../errors";

/**
 * Demo Mode belongs to one browser tab. Its id is kept in sessionStorage, so other tabs do not
 * see it and the browser drops it when the tab closes.
 */
const SESSION_KEY = "trusample.demo.session";
/** Everything the demo keeps in the tab starts with this. */
const PREFIX = "trusample.demo.";

export function readDemoSession(): string | null {
  if (typeof window === "undefined") return null;
  try {
    return window.sessionStorage.getItem(SESSION_KEY);
  } catch {
    // Storage is blocked, so no demo can have started.
    return null;
  }
}

/** Work that is still running when the demo ends has nowhere to write, and fails here instead. */
export function requireDemoSession(): string {
  const session = readDemoSession();
  if (!session) throw new ServiceError("unavailable", "The demo has ended.");
  return session;
}

/** Ids start with the time, so files left behind by old sessions can be found by age. */
export function openDemoSession(): void {
  closeDemoSession();
  const id = `${Date.now()}-${crypto.randomUUID().slice(0, 8)}`;
  window.sessionStorage.setItem(SESSION_KEY, id);
}

export function closeDemoSession(): void {
  for (const key of Object.keys(window.sessionStorage)) {
    if (key.startsWith(PREFIX)) window.sessionStorage.removeItem(key);
  }
}
