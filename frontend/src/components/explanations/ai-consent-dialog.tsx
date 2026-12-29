"use client";

import { Button } from "@/components/shared/button";
import { Modal } from "@/components/shared/dialog";
import { InlineError } from "@/components/shared/states";
import { useSubmission } from "@/hooks/use-submission";
import { services } from "@/services";
import { AI_DISCLOSURE_VERSION, AiDisclosure } from "./ai-disclosure";

interface AiConsentDialogProps {
  open: boolean;
  /** Runs only after the backend has recorded the consent. */
  onAgreed: () => void;
  onDecline: () => void;
}

/** The backend enforces the consent. This only explains it and asks for it. */
export function AiConsentDialog({ open, onAgreed, onDecline }: AiConsentDialogProps) {
  return (
    <Modal open={open} onClose={onDecline} title="Send data to Anthropic for AI explanations?">
      <AiConsentForm onAgreed={onAgreed} onDecline={onDecline} />
    </Modal>
  );
}

function AiConsentForm({ onAgreed, onDecline }: Omit<AiConsentDialogProps, "open">) {
  const { submit, saving, failure } = useSubmission();
  return (
    <div className="space-y-4">
      <AiDisclosure />
      {failure && <InlineError>{failure}</InlineError>}
      <div className="flex flex-wrap justify-end gap-2 pt-2">
        <Button disabled={saving} onClick={onDecline}>
          Do Not Send
        </Button>
        <Button
          variant="primary"
          busy={saving}
          onClick={() =>
            submit(() => services.explanations.giveConsent(AI_DISCLOSURE_VERSION), onAgreed)
          }
        >
          Agree and Continue
        </Button>
      </div>
    </div>
  );
}
