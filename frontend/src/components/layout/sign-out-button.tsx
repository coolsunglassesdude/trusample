"use client";

import { LogOut } from "lucide-react";
import { Button } from "@/components/shared/button";
import { useSubmission } from "@/hooks/use-submission";
import { routes } from "@/navigation/routes";
import { services } from "@/services";

/** A full load drops everything the screens still hold of this account. */
function leave() {
  // The browser's Back button can bring back a page it kept in memory, still showing the data.
  window.addEventListener("pageshow", (event) => {
    if (event.persisted) window.location.reload();
  });
  window.location.assign(routes.signIn);
}

/** Shown in the header of every app screen outside Demo Mode. */
export function SignOutButton() {
  const { submit, saving, failure } = useSubmission();

  return (
    <>
      {failure && (
        <p role="alert" className="text-[13px] text-error">
          {failure}
        </p>
      )}
      <Button size="sm" busy={saving} onClick={() => submit(services.auth.signOut, leave)}>
        <LogOut aria-hidden className="size-4 max-sm:hidden" />
        Sign Out
      </Button>
    </>
  );
}
