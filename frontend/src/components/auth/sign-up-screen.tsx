"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState } from "react";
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
  const nameError = name.trim() ? undefined : "Enter your name.";
  const emailError = findEmailError(email);
  const passwordError = findNewPasswordError(password);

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
        valid={!nameError && !emailError && !passwordError}
        submitLabel="Create Account"
        request={() =>
          services.auth.signUp({ name: name.trim(), email: email.trim(), password })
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
          </>
        )}
      </AuthForm>
    </AuthCard>
  );
}
