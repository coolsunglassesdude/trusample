"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { type ReactNode, useId, useState } from "react";
import { operator } from "@/components/legal/operator";
import { TERMS_VERSION } from "@/components/legal/terms-of-service";
import { Field, TextInput } from "@/components/shared/form";
import { routes } from "@/navigation/routes";
import { services } from "@/services";
import { AuthCard } from "./auth-card";
import { EmailField, findEmailError, findNewPasswordError, PasswordField } from "./auth-fields";
import { AuthForm } from "./auth-form";

const NAME_LIMIT = 120;

export function SignUpScreen() {
  const router = useRouter();
  const [name, setName] = useState("");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [accepted, setAccepted] = useState(false);
  const nameError = name.trim() ? undefined : "Enter your name.";
  const emailError = findEmailError(email);
  const passwordError = findNewPasswordError(password);
  const termsError = accepted
    ? undefined
    : "Confirm your age and accept the terms to create an account.";

  return (
    <AuthCard
      title="Create an account"
      description="Keep your research projects and their validation history in one place."
      footer={
        <>
          Already have an account?{" "}
          <Link href={routes.signIn} className="font-semibold text-brand hover:underline">
            Sign in
          </Link>
        </>
      }
    >
      <AuthForm
        valid={!nameError && !emailError && !passwordError && !termsError}
        submitLabel="Create Account"
        request={() =>
          services.auth.signUp({
            name: name.trim(),
            email: email.trim(),
            password,
            termsVersion: TERMS_VERSION,
          })
        }
        onConfirmed={() => router.push(routes.verifyEmail)}
      >
        {(showErrors) => (
          <>
            <Field label="Full name" error={showErrors ? nameError : undefined}>
              {(control) => (
                <TextInput
                  {...control}
                  autoComplete="name"
                  value={name}
                  maxLength={NAME_LIMIT}
                  onChange={(event) => setName(event.target.value)}
                />
              )}
            </Field>
            <EmailField
              value={email}
              onChange={setEmail}
              error={showErrors ? emailError : undefined}
            />
            <PasswordField
              isNew
              value={password}
              onChange={setPassword}
              error={showErrors ? passwordError : undefined}
            />
            <TermsField
              accepted={accepted}
              onChange={setAccepted}
              error={showErrors ? termsError : undefined}
            />
          </>
        )}
      </AuthForm>
    </AuthCard>
  );
}

interface TermsFieldProps {
  accepted: boolean;
  onChange: (accepted: boolean) => void;
  error?: string;
}

function TermsField({ accepted, onChange, error }: TermsFieldProps) {
  const errorId = useId();
  return (
    <div>
      <label className="flex cursor-pointer items-start gap-3">
        <input
          type="checkbox"
          checked={accepted}
          onChange={(event) => onChange(event.target.checked)}
          aria-invalid={error ? true : undefined}
          aria-describedby={error ? errorId : undefined}
          className="mt-0.5 size-4 shrink-0 accent-brand"
        />
        <span>
          I am at least {operator.minimumAge} years old, accept the{" "}
          <LegalLink href={routes.terms}>Terms of Service</LegalLink> and have read the{" "}
          <LegalLink href={routes.privacy}>Privacy Policy</LegalLink>.
        </span>
      </label>
      {error && (
        <p id={errorId} className="mt-1.5 text-[13px] text-error">
          {error}
        </p>
      )}
    </div>
  );
}

/** Opens a new tab, so that what was typed is not lost. */
function LegalLink({ href, children }: { href: string; children: ReactNode }) {
  return (
    <Link
      href={href}
      target="_blank"
      className="font-semibold text-brand underline underline-offset-2"
    >
      {children}
    </Link>
  );
}
