"use client";

import { type ReactNode, useState } from "react";
import { ButtonLink } from "@/components/shared/button";
import { routes } from "@/navigation/routes";
import { AuthCard } from "./auth-card";
import { findNewPasswordError, PasswordField } from "./auth-fields";
import { AuthForm } from "./auth-form";

interface LinkPasswordScreenProps {
  title: string;
  description: string;
  submitLabel: string;
  /** Whether a new password is chosen, instead of entering the one from the sign-up. */
  isNew?: boolean;
  request: (password: string) => Promise<void>;
  /** Shown only after the backend has confirmed the request. */
  confirmation: string;
  footer: ReactNode;
}

/**
 * Behind an emailed link. Opening it changes nothing until the form is sent, because mail programs
 * open links to check them.
 */
export function LinkPasswordScreen({
  title,
  description,
  submitLabel,
  isNew = false,
  request,
  confirmation,
  footer,
}: LinkPasswordScreenProps) {
  const [password, setPassword] = useState("");
  const [confirmed, setConfirmed] = useState(false);
  const missing = password ? undefined : "Enter your password.";
  const passwordError = isNew ? findNewPasswordError(password) : missing;

  if (confirmed) {
    return (
      <AuthCard title={title} description={confirmation} footer={null}>
        <ButtonLink href={routes.signIn} variant="primary" className="w-full">
          Sign In
        </ButtonLink>
      </AuthCard>
    );
  }
  return (
    <AuthCard title={title} description={description} footer={footer}>
      <AuthForm
        valid={!passwordError}
        submitLabel={submitLabel}
        request={() => request(password)}
        onConfirmed={() => setConfirmed(true)}
      >
        {(showErrors) => (
          <PasswordField
            label={isNew ? "New password" : undefined}
            isNew={isNew}
            value={password}
            onChange={setPassword}
            error={showErrors ? passwordError : undefined}
          />
        )}
      </AuthForm>
    </AuthCard>
  );
}
