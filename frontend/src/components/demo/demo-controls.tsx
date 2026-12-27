"use client";

import { FlaskConical, LogOut } from "lucide-react";
import { useState } from "react";
import { Button, ButtonLink } from "@/components/shared/button";
import { ConfirmDialog, Modal } from "@/components/shared/dialog";
import { useSubmission } from "@/hooks/use-submission";
import { useWalkthroughPosition } from "@/hooks/use-walkthrough-position";
import { routes } from "@/navigation/routes";
import { demoMode } from "@/services";

/** Shown in the header of every app screen while Demo Mode is on. */
export function DemoControls() {
  const [open, setOpen] = useState(false);
  const [confirming, setConfirming] = useState(false);
  const { submit, saving, failure } = useSubmission();
  const [walkthrough, setWalkthrough] = useWalkthroughPosition();

  const reset = () =>
    // A full load drops every screen's cached copy of the old data.
    submit(demoMode.reset, () => window.location.assign(routes.dashboard));

  return (
    <>
      <button
        type="button"
        onClick={() => setOpen(true)}
        className="flex h-8 shrink-0 items-center gap-1.5 rounded-full bg-brand px-3 text-xs font-bold tracking-wide text-white hover:bg-brand-accent"
      >
        <FlaskConical aria-hidden className="size-3.5 max-sm:hidden" />
        DEMO MODE
      </button>
      <ButtonLink href={routes.demoExit} size="sm">
        <LogOut aria-hidden className="size-4 max-sm:hidden" />
        Exit Demo
      </ButtonLink>

      <Modal
        open={open && !confirming}
        onClose={() => setOpen(false)}
        title="You are in Demo Mode"
        description="Projects, files, findings, AI explanations and reports here are invented for demonstration and are not scientific results. Your changes stay in this browser tab, separate from any real account or project, and are removed when you exit."
      >
        <p className="text-muted">
          You can add your own files too. They never leave this browser, and only the sample
          datasets can be validated.
        </p>
        <div className="mt-5 flex flex-wrap justify-end gap-2">
          <Button onClick={() => setConfirming(true)}>Reset Demo</Button>
          {!walkthrough.open && (
            <Button
              onClick={() => {
                setWalkthrough({ ...walkthrough, open: true });
                setOpen(false);
              }}
            >
              Show Walkthrough
            </Button>
          )}
          <Button data-autofocus variant="primary" onClick={() => setOpen(false)}>
            Continue Demo
          </Button>
        </div>
      </Modal>

      <ConfirmDialog
        open={confirming}
        title="Reset the demo?"
        description="Everything you changed or added in this demo will be replaced by the original sample data. This cannot be undone."
        confirmLabel="Reset Demo"
        busy={saving}
        error={failure}
        onConfirm={reset}
        onCancel={() => setConfirming(false)}
      />
    </>
  );
}
