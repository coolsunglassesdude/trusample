import type { ProgressListener } from "../contracts";
import { ServiceError } from "../errors";

/** SIMULATED BACKEND. Adds latency. */

const LATENCY_MS = 350;
const TRANSFER_STEPS = 10;
const TRANSFER_STEP_MS = 110;

/** Explanation failures affect every other explanation, to show partial results and retry. */
type FailureKind = "requests" | "explanations" | "reports";

export interface Network {
  simulateRequest: <T>(work: () => T) => Promise<T>;
  /** Paces an upload so progress is visible. The file itself never leaves the browser. */
  simulateTransfer: (onProgress: ProgressListener) => Promise<void>;
  shouldFail: (kind: FailureKind) => boolean;
}

/** Nothing fails unless a test passes `shouldFail`. The application and the demo never do. */
export function createNetwork(shouldFail: Network["shouldFail"] = () => false): Network {
  return {
    shouldFail,

    async simulateRequest(work) {
      await delay(LATENCY_MS);
      if (shouldFail("requests")) {
        throw new ServiceError("unavailable", "The service did not respond. Try again.");
      }
      return work();
    },

    async simulateTransfer(onProgress) {
      for (let step = 1; step <= TRANSFER_STEPS; step += 1) {
        await delay(TRANSFER_STEP_MS);
        if (shouldFail("requests") && step > TRANSFER_STEPS / 3) {
          throw new ServiceError("unavailable", "The upload was interrupted. Try again.");
        }
        onProgress(step / TRANSFER_STEPS);
      }
    },
  };
}

function delay(ms: number): Promise<void> {
  return new Promise((resolve) => setTimeout(resolve, ms));
}
