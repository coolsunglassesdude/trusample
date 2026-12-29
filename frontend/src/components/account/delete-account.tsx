"use client";

import { Trash2 } from "lucide-react";
import { type FormEvent, useState } from "react";
import { PasswordField } from "@/components/auth/auth-fields";
import { Button } from "@/components/shared/button";
import { Modal } from "@/components/shared/dialog";
import { InlineError } from "@/components/shared/states";
import { useSubmission } from "@/hooks/use-submission";
import { routes } from "@/navigation/routes";
import { type AccountDetails, services } from "@/services";
import { leaveAccount } from "@/utils/leave-account";
import { pluralize } from "@/utils/format";

interface DeleteAccountProps {
  account: AccountDetails;
  /** Loads the account again, because its projects may have changed. */
  onFailure: () => void;
}

export function DeleteAccountButton(props: DeleteAccountProps) {
  const [open, setOpen] = useState(false);
  const [deleting, setDeleting] = useState(false);
  // Closing it now would hide whether the account was deleted.
  const close = () => {
    if (!deleting) setOpen(false);
  };
  return (
    <>
      <Button variant="danger" onClick={() => setOpen(true)}>
        <Trash2 aria-hidden className="size-4" />
        Delete Account
      </Button>
      <Modal open={open} onClose={close} title="Delete your account?">
        <DeleteAccountForm {...props} onCancel={close} onDeleting={setDeleting} />
      </Modal>
    </>
  );
}

function DeleteAccountForm({
  account,
  onFailure,
  onCancel,
  onDeleting,
}: DeleteAccountProps & { onCancel: () => void; onDeleting: (deleting: boolean) => void }) {
  const [password, setPassword] = useState("");
  const { submit, saving, failure } = useSubmission();
  const { ownProjects, sharedProjects } = account;

  function handleSubmit(event: FormEvent) {
    event.preventDefault();
    if (!password) return;
    onDeleting(true);
    submit(
      () =>
        services.auth.deleteAccount({ password, ownProjects, sharedProjects }).catch((error) => {
          onDeleting(false);
          // So that pressing Enter twice can't confirm numbers that nobody has read yet.
          setPassword("");
          onFailure();
          throw error;
        }),
      () => leaveAccount(routes.home),
    );
  }

  return (
    <form noValidate onSubmit={handleSubmit} className="space-y-4">
      <ul className="list-disc space-y-1.5 pl-5 text-pretty">
        <li>
          Your account, <strong className="wrap-anywhere">{account.email}</strong>, is deleted, and
          you are signed out everywhere.
        </li>
        {ownProjects > 0 && (
          <li>
            <strong>{pluralize(ownProjects, "project")}</strong> that only you can open{" "}
            {ownProjects === 1 ? "is" : "are"} deleted, with all documents, original files, datasets,
            results, explanations and reports.
          </li>
        )}
        {sharedProjects > 0 && (
          <li>
            <strong>{pluralize(sharedProjects, "shared project")}</strong>{" "}
            {sharedProjects === 1 ? "stays" : "stay"} for the other members, including the files that
            you added. You lose access.
          </li>
        )}
      </ul>
      <p className="font-semibold">This cannot be undone.</p>
      <PasswordField value={password} onChange={setPassword} />
      {failure && <InlineError>{failure}</InlineError>}
      <div className="flex justify-end gap-2 pt-2">
        <Button data-autofocus disabled={saving} onClick={onCancel}>
          Cancel
        </Button>
        <Button type="submit" variant="danger" busy={saving} disabled={!password}>
          Delete account
        </Button>
      </div>
    </form>
  );
}
