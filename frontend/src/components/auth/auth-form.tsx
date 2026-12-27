"use client";

import { type FormEvent, type ReactNode, useState } from "react";
import { Button } from "@/components/shared/button";
import { InlineError } from "@/components/shared/states";
import { useSubmission } from "@/hooks/use-submission";

interface AuthFormProps {
  /** False while a field has an error. Nothing is requested then. */
  valid: boolean;
  submitLabel: string;
  request: () => Promise<void>;
  /** Runs only after the backend has confirmed the request. */
  onConfirmed: () => void;
  /** Receives whether field errors should show, which starts with the first attempt. */
  children: (showErrors: boolean) => ReactNode;
}

/**
 * The inputs have no `name` on purpose: if the page is submitted before its scripts load, the
 * browser then has nothing to put into the address.
 */
export function AuthForm({ valid, submitLabel, request, onConfirmed, children }: AuthFormProps) {
  const [showErrors, setShowErrors] = useState(false);
  const { submit, saving, failure } = useSubmission();

  function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!valid) {
      const form = event.currentTarget;
      setShowErrors(true);
      setTimeout(() => form.querySelector<HTMLElement>("[aria-invalid=true]")?.focus());
      return;
    }
    submit(request, onConfirmed);
  }

  return (
    <form noValidate onSubmit={handleSubmit} className="space-y-4">
      {children(showErrors)}
      {failure && <InlineError>{failure}</InlineError>}
      <Button type="submit" variant="primary" busy={saving} className="w-full">
        {submitLabel}
      </Button>
    </form>
  );
}
