"use client";

import { services } from "@/services";
import { EmailLinkScreen } from "./email-link-screen";

export function VerifyEmailScreen() {
  return (
    <EmailLinkScreen
      title="Verify your email"
      description={
        services.auth.available
          ? "Open the link in the email we sent after you signed up. If it has not arrived, request another one."
          : "New accounts will be confirmed with a link sent by email. Email delivery is not connected yet, so no link has been sent."
      }
      submitLabel="Resend Verification Link"
      request={(email) => services.auth.resendVerification(email)}
      confirmation="If this address is waiting for verification, a new link is on its way."
    />
  );
}
