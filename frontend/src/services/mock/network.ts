import type { ProgressListener } from "../contracts";
import { ServiceError } from "../errors";

/** SIMULATED BACKEND. Adds latency and, when switched on, request failures. */

const LATENCY_MS = 350;
const TRANSFER_STEPS = 10;
const TRANSFER_STEP_MS = 110;
const FAIL_KEY = "trusample.mock.failRequests";

export function getFailRequests(): boolean {
  return window.localStorage.getItem(FAIL_KEY) === "1";
}

export function setFailRequests(fail: boolean): void {
  if (fail) window.localStorage.setItem(FAIL_KEY, "1");
  else window.localStorage.removeItem(FAIL_KEY);
}

export async function simulateRequest<T>(work: () => T): Promise<T> {
  await delay(LATENCY_MS);
  if (getFailRequests()) {
    throw new ServiceError("unavailable", "The service did not respond. Try again.");
  }
  return work();
}

/** Paces an upload so progress is visible. The file itself never leaves the browser. */
export async function simulateTransfer(onProgress: ProgressListener): Promise<void> {
  for (let step = 1; step <= TRANSFER_STEPS; step += 1) {
    await delay(TRANSFER_STEP_MS);
    if (getFailRequests() && step > TRANSFER_STEPS / 3) {
      throw new ServiceError("unavailable", "The upload was interrupted. Try again.");
    }
    onProgress(step / TRANSFER_STEPS);
  }
}

function delay(ms: number): Promise<void> {
  return new Promise((resolve) => setTimeout(resolve, ms));
}
