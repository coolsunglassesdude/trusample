"use client";

import { useCallback, useRef, useState } from "react";
import { toServiceError } from "@/services";

/**
 * Runs a form's save request once at a time. The ref blocks a second submit that
 * arrives before React has re-rendered the disabled button.
 */
export function useSubmission() {
  const inFlight = useRef(false);
  const [saving, setSaving] = useState(false);
  const [failure, setFailure] = useState<string | null>(null);

  const submit = useCallback(
    async <T>(request: () => Promise<T>, onSuccess: (result: T) => void) => {
      if (inFlight.current) return;
      inFlight.current = true;
      setSaving(true);
      setFailure(null);
      const outcome = await request().then(
        (result) => ({ result }),
        (error: unknown) => ({ error: toServiceError(error) }),
      );
      inFlight.current = false;
      setSaving(false);
      if ("error" in outcome) setFailure(outcome.error.message);
      else onSuccess(outcome.result);
    },
    [],
  );

  return { submit, saving, failure };
}
