"use client";

import { useLinkKey } from "@/hooks/use-link-key";
import { services } from "@/services";
import { EmailLinkScreen } from "./email-link-screen";
import { LinkPasswordScreen } from "./link-password-screen";

/** Confirms the address with the key from the emailed link. Without one, it can request a link. */
export function VerifyEmailScreen() {
  const [token, forget] = useLinkKey();
  if (token === undefined) return null;
  if (token !== null) {
    return (
      <LinkPasswordScreen
        key={token}
        title="Confirm your email address"
        description="Enter the password that you chose when you signed up."
        submitLabel="Confirm Address"
        request={(password) => services.auth.confirmEmail({ token, password })}
        confirmation="Your address is confirmed. You can sign in now."
        footer={
          <>
            Link not working?{" "}
            <button
              type="button"
              onClick={forget}
              className="font-semibold text-brand hover:underline"
            >
              Request another one
            </button>
          </>
        }
      />
    );
  }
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
