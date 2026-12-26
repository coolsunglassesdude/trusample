import { ServiceError } from "../errors";

/** SIMULATED BACKEND. Adds latency and, when switched on, request failures. */

const LATENCY_MS = 350;
const FAIL_KEY = "trusample.mock.failRequests";

export function getFailRequests(): boolean {
  return window.localStorage.getItem(FAIL_KEY) === "1";
}

export function setFailRequests(fail: boolean): void {
  if (fail) window.localStorage.setItem(FAIL_KEY, "1");
  else window.localStorage.removeItem(FAIL_KEY);
}

export async function simulateRequest<T>(work: () => T): Promise<T> {
  await new Promise((resolve) => setTimeout(resolve, LATENCY_MS));
  if (getFailRequests()) {
    throw new ServiceError("unavailable", "The service did not respond. Try again.");
  }
  return work();
}
