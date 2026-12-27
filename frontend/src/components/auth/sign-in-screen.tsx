"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState } from "react";
import { routes } from "@/navigation/routes";
import { services } from "@/services";
import { AuthCard } from "./auth-card";
import { EmailField, findEmailError, PasswordField } from "./auth-fields";
import { AuthForm } from "./auth-form";

export function SignInScreen() {
  const router = useRouter();
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const emailError = findEmailError(email);
  const passwordError = password ? undefined : "Enter your password.";

  return (
    <AuthCard
      title="Sign in"
      description="Open your projects, datasets and validation history."
      footer={
        <>
          New to TruSample?{" "}
          <Link href={routes.signUp} className="font-semibold text-brand hover:underline">
            Create an account
          </Link>
        </>
      }
    >
      <AuthForm
        valid={!emailError && !passwordError}
        submitLabel="Sign In"
        request={() => services.auth.signIn({ email: email.trim(), password })}
        onConfirmed={() => router.push(routes.dashboard)}
      >
        {(showErrors) => (
          <>
            <EmailField
              value={email}
              onChange={setEmail}
              error={showErrors ? emailError : undefined}
            />
            <PasswordField
              value={password}
              onChange={setPassword}
              error={showErrors ? passwordError : undefined}
            />
            <p className="text-right text-[13px]">
              <Link href={routes.forgotPassword} className="font-semibold text-brand hover:underline">
                Forgot password?
              </Link>
            </p>
          </>
        )}
      </AuthForm>
    </AuthCard>
  );
}
