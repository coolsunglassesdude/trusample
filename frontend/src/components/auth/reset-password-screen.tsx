"use client";

import Link from "next/link";
import { ButtonLink } from "@/components/shared/button";
import { useLinkKey } from "@/hooks/use-link-key";
import { routes } from "@/navigation/routes";
import { services } from "@/services";
import { AuthCard } from "./auth-card";
import { LinkPasswordScreen } from "./link-password-screen";

const TITLE = "Choose a new password";

export function ResetPasswordScreen() {
  const [token] = useLinkKey();
  if (token === undefined) return null;
  if (token === null) {
    return (
      <AuthCard
        title={TITLE}
        description="Open the link in the email again and copy all of it, or request another one."
        footer={null}
      >
        <ButtonLink href={routes.forgotPassword} variant="primary" className="w-full">
          Request Reset Link
        </ButtonLink>
      </AuthCard>
    );
  }
  return (
    <LinkPasswordScreen
      key={token}
      isNew
      title={TITLE}
      description="You will be signed out everywhere."
      submitLabel="Save Password"
      request={(password) => services.auth.resetPassword({ token, password })}
      confirmation="Your password is changed. You can sign in now."
      footer={
        <>
          Link not working?{" "}
          <Link href={routes.forgotPassword} className="font-semibold text-brand hover:underline">
            Request another one
          </Link>
        </>
      }
    />
  );
}
