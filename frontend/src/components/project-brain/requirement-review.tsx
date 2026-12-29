"use client";

import { Check, Plus, ShieldCheck, X } from "lucide-react";
import { type FormEvent, useState } from "react";
import { StatusBadge } from "@/components/shared/badge";
import { Button } from "@/components/shared/button";
import { ConfirmDialog } from "@/components/shared/dialog";
import { Field, Select, TextArea } from "@/components/shared/form";
import { InlineError } from "@/components/shared/states";
import { useToast } from "@/components/shared/toast";
import { useDemoMode } from "@/hooks/use-demo-mode";
import { useSubmission } from "@/hooks/use-submission";
import { services } from "@/services";
import {
  type DocumentDetails,
  type MethodologyRequirement,
  REQUIREMENT_KINDS,
  type RequirementDecision,
  type RequirementKind,
} from "@/types";
import { cn } from "@/utils/cn";
import { pluralize } from "@/utils/format";
import { requirementKindLabels } from "@/utils/labels";

interface RequirementReviewProps {
  document: DocumentDetails;
  onChange: (next: DocumentDetails) => void;
}

/** The researcher decides which requirements may drive strict validation. */
export function RequirementReview({ document, onChange }: RequirementReviewProps) {
  const { submit, saving, failure } = useSubmission();
  const [lastDecided, setLastDecided] = useState<string>();
  const demo = useDemoMode();
  const { requirements } = document;
  const open = document.status === "needs_review";

  function decide(requirement: MethodologyRequirement, choice: RequirementDecision) {
    // Pressing the current choice again clears it.
    const decision = requirement.decision === choice ? "pending" : choice;
    setLastDecided(requirement.id);
    submit(
      () =>
        services.documents.decideRequirement(
          document.projectId,
          document.id,
          requirement.id,
          decision,
        ),
      onChange,
    );
  }

  return (
    <section
      aria-labelledby="requirements"
      data-tour="requirements"
      className="border-t border-line pt-5"
    >
      <h3 id="requirements" className="font-bold">
        Methodology requirements
      </h3>
      <p className="mt-1 text-muted">{describeReview(document, demo === true)}</p>

      {requirements.length > 0 && (
        <ul className="mt-3 divide-y divide-line">
          {requirements.map((requirement) => (
            <li key={requirement.id} className="py-3.5">
              <div className="flex flex-wrap items-start justify-between gap-x-4 gap-y-2">
                <div className="min-w-0 flex-1 basis-56">
                  <p className="text-[13px] font-semibold text-muted">
                    {requirementKindLabels[requirement.kind]}
                  </p>
                  <p className="mt-0.5 break-words">{requirement.statement}</p>
                  <p className="mt-0.5 text-[13px] text-muted">
                    {requirement.source ?? "Added by you"}
                  </p>
                </div>
                {open ? (
                  <DecisionButtons
                    requirement={requirement}
                    disabled={saving}
                    onDecide={(choice) => decide(requirement, choice)}
                  />
                ) : (
                  <DecisionBadge decision={requirement.decision} />
                )}
              </div>
              {/* Here, because the end of a long list is out of sight. */}
              {failure && requirement.id === lastDecided && (
                <div className="mt-2">
                  <InlineError>{failure}</InlineError>
                </div>
              )}
            </li>
          ))}
        </ul>
      )}

      {open && (
        <>
          <AddRequirement document={document} onChange={onChange} />
          <VerifyMethodology document={document} onChange={onChange} />
        </>
      )}
    </section>
  );
}

function describeReview(
  { status, verified, requirements }: DocumentDetails,
  demo: boolean,
): string {
  if (verified) {
    return "Verified by you. Confirmed requirements can drive strict validation, and this version is locked.";
  }
  if (status === "processing") return "Requirements appear here once processing finishes.";
  if (status === "failed") return "Processing failed, so no requirements are available.";
  if (requirements.length === 0) {
    return demo
      ? "Documents you upload in the demo are stored, but not read. Add the requirements your data should be checked against."
      : "No requirements were found in this document. Add the ones your data should be checked against.";
  }
  return "Check each requirement against the document. Only the ones you confirm become validation rules.";
}

function DecisionBadge({ decision }: { decision: RequirementDecision }) {
  if (decision === "confirmed") return <StatusBadge tone="green">Confirmed</StatusBadge>;
  if (decision === "rejected") return <StatusBadge tone="neutral">Rejected</StatusBadge>;
  return <StatusBadge tone="amber">Not reviewed</StatusBadge>;
}

function DecisionButtons({
  requirement,
  disabled,
  onDecide,
}: {
  requirement: MethodologyRequirement;
  disabled: boolean;
  onDecide: (choice: "confirmed" | "rejected") => void;
}) {
  const name = requirementKindLabels[requirement.kind];
  const options = [
    { choice: "confirmed", label: "Confirm", icon: Check, active: "bg-brand-soft text-brand" },
    { choice: "rejected", label: "Reject", icon: X, active: "bg-error-soft text-error" },
  ] as const;
  return (
    <div
      role="group"
      aria-label={`Decision for ${name}`}
      className="flex divide-x divide-line overflow-hidden rounded-lg border border-line"
    >
      {options.map(({ choice, label, icon: Icon, active }) => {
        const pressed = requirement.decision === choice;
        return (
          <button
            key={choice}
            type="button"
            aria-pressed={pressed}
            disabled={disabled}
            onClick={() => onDecide(choice)}
            className={cn(
              "flex h-8 items-center gap-1 px-2.5 text-[13px] font-semibold transition-colors focus-visible:-outline-offset-2",
              pressed ? active : "text-muted hover:bg-subtle hover:text-ink",
            )}
          >
            <Icon aria-hidden className="size-3.5" />
            {label}
          </button>
        );
      })}
    </div>
  );
}

function AddRequirement({ document, onChange }: RequirementReviewProps) {
  const [open, setOpen] = useState(false);
  const [kind, setKind] = useState<RequirementKind>("sample_size");
  const [statement, setStatement] = useState("");
  const [showError, setShowError] = useState(false);
  const { submit, saving, failure } = useSubmission();
  const statementError = statement.trim() ? undefined : "Describe the requirement.";

  if (!open) {
    return (
      <Button size="sm" className="mt-2" onClick={() => setOpen(true)}>
        <Plus aria-hidden className="size-4" />
        Add requirement
      </Button>
    );
  }

  function handleSubmit(event: FormEvent) {
    event.preventDefault();
    if (statementError) {
      setShowError(true);
      return;
    }
    submit(
      () =>
        services.documents.addRequirement(document.projectId, document.id, { kind, statement }),
      (next) => {
        setOpen(false);
        setStatement("");
        setShowError(false);
        onChange(next);
      },
    );
  }

  return (
    <form
      noValidate
      onSubmit={handleSubmit}
      className="mt-2 space-y-3 rounded-lg border border-line bg-subtle p-4"
    >
      <Field label="Requirement type">
        {(control) => (
          <Select
            {...control}
            value={kind}
            onChange={(event) => setKind(event.target.value as RequirementKind)}
            options={REQUIREMENT_KINDS.map((value) => ({
              value,
              label: requirementKindLabels[value],
            }))}
          />
        )}
      </Field>
      <Field
        label="What the document requires"
        error={showError ? statementError : undefined}
      >
        {(control) => (
          <TextArea
            {...control}
            value={statement}
            maxLength={300}
            placeholder={
              kind === "required_variables"
                ? "Example: Plot, nitrogen rate, grain yield"
                : "Example: 24 samples per treatment group"
            }
            onChange={(event) => setStatement(event.target.value)}
          />
        )}
      </Field>
      {failure && <InlineError>{failure}</InlineError>}
      <div className="flex justify-end gap-2">
        <Button size="sm" onClick={() => setOpen(false)}>
          Cancel
        </Button>
        <Button size="sm" type="submit" variant="primary" busy={saving}>
          Add requirement
        </Button>
      </div>
    </form>
  );
}

function VerifyMethodology({ document, onChange }: RequirementReviewProps) {
  const [confirming, setConfirming] = useState(false);
  const { submit, saving, failure } = useSubmission();
  const showToast = useToast();
  const pending = document.requirements.filter((item) => item.decision === "pending").length;
  const confirmed = document.requirements.filter((item) => item.decision === "confirmed").length;
  const ready = pending === 0 && confirmed > 0;

  let hint = `${pluralize(confirmed, "requirement")} confirmed.`;
  if (pending > 0) hint = `Decide on ${pluralize(pending, "more requirement")} to verify.`;
  else if (confirmed === 0) hint = "Confirm at least one requirement to verify.";

  return (
    <div className="mt-5 flex flex-wrap items-center justify-between gap-3 rounded-lg bg-brand-tint p-4">
      <p role="status" className="font-semibold">
        {hint}
      </p>
      <Button size="sm" variant="primary" disabled={!ready} onClick={() => setConfirming(true)}>
        <ShieldCheck aria-hidden className="size-4" />
        Verify methodology
      </Button>
      <ConfirmDialog
        open={confirming}
        title="Verify this methodology?"
        description={`${pluralize(confirmed, "confirmed requirement")} from ${document.filename} v${document.version} will be available to strict validation. This version is then locked. To change it later, upload a new version.`}
        confirmLabel="Verify methodology"
        variant="primary"
        busy={saving}
        error={failure}
        onCancel={() => setConfirming(false)}
        onConfirm={() =>
          submit(
            () => services.documents.verify(document.projectId, document.id),
            (next) => {
              setConfirming(false);
              showToast("Methodology verified");
              onChange(next);
            },
          )
        }
      />
    </div>
  );
}
