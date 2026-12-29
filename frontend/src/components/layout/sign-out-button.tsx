"use client";

import { LogOut } from "lucide-react";
import { Button } from "@/components/shared/button";
import { useSubmission } from "@/hooks/use-submission";
import { routes } from "@/navigation/routes";
import { services } from "@/services";
import { leaveAccount } from "@/utils/leave-account";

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
      <Button
        size="sm"
        busy={saving}
        onClick={() => submit(services.auth.signOut, () => leaveAccount(routes.signIn))}
      >
        <LogOut aria-hidden className="size-4 max-sm:hidden" />
        Sign Out
      </Button>
    </>
  );
}
