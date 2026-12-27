"use client";

import { services } from "@/services";
import { EmailLinkScreen } from "./email-link-screen";

export function ForgotPasswordScreen() {
  return (
    <EmailLinkScreen
      title="Forgot your password?"
      description="Enter the address of your account to request a link for choosing a new password."
      submitLabel="Request Reset Link"
      request={(email) => services.auth.requestPasswordReset(email)}
      confirmation="If this address has an account, a reset link is on its way."
    />
  );
}
