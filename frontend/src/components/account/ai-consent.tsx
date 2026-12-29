"use client";

import { useState } from "react";
import { AiConsentDialog } from "@/components/explanations/ai-consent-dialog";
import { Button } from "@/components/shared/button";
import { Card } from "@/components/shared/card";
import { ErrorState, InlineError, Skeleton, StaleNotice } from "@/components/shared/states";
import { useResource } from "@/hooks/use-resource";
import { useSubmission } from "@/hooks/use-submission";
import { services } from "@/services";
import { formatDateTime } from "@/utils/format";

/** Shows whether this person agreed to AI explanations, and lets them change it. */
export function AiConsent() {
  const consent = useResource("ai-consent", () => services.explanations.getConsent());
  const { submit, saving, failure } = useSubmission();
  const [asking, setAsking] = useState(false);

  if (consent.status === "error") {
    return <ErrorState error={consent.error} onRetry={consent.reload} />;
  }
  if (consent.status === "loading") return <Skeleton className="h-32" />;

  const givenAt = consent.data?.givenAt;
  return (
    <Card className="p-5">
      <div aria-live="polite" className="mb-4 space-y-1 text-pretty">
        {givenAt ? (
          <>
            <p className="font-semibold">You agreed on {formatDateTime(givenAt)}.</p>
            <p className="text-muted">
              When you request explanations, parts of your research data are sent to Anthropic. If you
              withdraw, nothing more is sent. Explanations that exist already stay.
            </p>
          </>
        ) : (
          <>
            <p className="font-semibold">You have not agreed.</p>
            <p className="text-muted">
              Your requests send nothing to Anthropic. You are asked before the first explanation, or
              can read about it here.
            </p>
          </>
        )}
      </div>
      {consent.stale && (
        <div className="mb-4">
          <StaleNotice onRetry={consent.reload} />
        </div>
      )}
      {failure && (
        <div className="mb-4">
          <InlineError>{failure}</InlineError>
        </div>
      )}
      {givenAt ? (
        <Button
          busy={saving}
          onClick={() => submit(() => services.explanations.withdrawConsent(), consent.replace)}
        >
          Withdraw Consent
        </Button>
      ) : (
        <Button onClick={() => setAsking(true)}>Read and Decide</Button>
      )}
      <AiConsentDialog
        open={asking}
        onAgreed={() => {
          setAsking(false);
          consent.reload();
        }}
        onDecline={() => setAsking(false)}
      />
    </Card>
  );
}
