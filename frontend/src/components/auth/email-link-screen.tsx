"use client";

import Link from "next/link";
import { useState } from "react";
import { routes } from "@/navigation/routes";
import { AuthCard } from "./auth-card";
import { EmailField, findEmailError } from "./auth-fields";
import { AuthForm } from "./auth-form";

interface EmailLinkScreenProps {
  title: string;
  description: string;
  submitLabel: string;
  request: (email: string) => Promise<void>;
  /** Shown only after the backend has confirmed the request. */
  confirmation: string;
}

/** Asks for an address and requests one email to it. */
export function EmailLinkScreen({
  title,
  description,
  submitLabel,
  request,
  confirmation,
}: EmailLinkScreenProps) {
  const [email, setEmail] = useState("");
  const [confirmed, setConfirmed] = useState(false);
  const emailError = findEmailError(email);

  return (
    <AuthCard
      title={title}
      description={description}
      footer={
        <Link href={routes.signIn} className="font-semibold text-brand hover:underline">
          Back to sign in
        </Link>
      }
    >
      <AuthForm
        valid={!emailError}
        submitLabel={submitLabel}
        request={() => request(email.trim())}
        onConfirmed={() => setConfirmed(true)}
      >
        {(showErrors) => (
          <>
            <EmailField
              value={email}
              onChange={(value) => {
                setEmail(value);
                setConfirmed(false);
              }}
              error={showErrors ? emailError : undefined}
            />
            {confirmed && (
              <p role="status" className="rounded-lg bg-brand-soft px-3 py-2 text-brand">
                {confirmation}
              </p>
            )}
          </>
        )}
      </AuthForm>
    </AuthCard>
  );
}
