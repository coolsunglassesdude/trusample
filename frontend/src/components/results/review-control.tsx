"use client";

import { useId } from "react";
import { InlineError } from "@/components/shared/states";
import { useSubmission } from "@/hooks/use-submission";
import { services } from "@/services";
import { type Finding, REVIEW_STATUSES, type RunResults } from "@/types";
import { cn } from "@/utils/cn";
import { reviewStatusLabels } from "@/utils/labels";

interface ReviewControlProps {
  projectId: string;
  finding: Finding;
  onChange: (results: RunResults) => void;
}

/** The researcher's own status. It never touches what Python recorded. */
export function ReviewControl({ projectId, finding, onChange }: ReviewControlProps) {
  const name = useId();
  const { submit, saving, failure } = useSubmission();
  return (
    <fieldset data-tour="finding-review" disabled={saving} aria-busy={saving || undefined}>
      <legend className="font-bold">Your review</legend>
      <p className="mt-0.5 text-[13px] text-muted">
        This records your decision. The finding and the dataset stay as they are.
      </p>
      <div className="mt-3 grid grid-cols-2 gap-2 sm:grid-cols-4">
        {REVIEW_STATUSES.map((status) => {
          const selected = status === finding.reviewStatus;
          return (
            <label
              key={status}
              className={cn(
                "flex min-h-10 cursor-pointer items-center justify-center rounded-lg border px-2 py-1.5 text-center text-[13px] font-semibold transition-colors",
                "has-focus-visible:outline-2 has-focus-visible:outline-offset-2 has-focus-visible:outline-brand-accent",
                selected
                  ? "border-brand-accent bg-brand-tint text-brand"
                  : "border-line hover:border-gray-300",
                saving && "cursor-wait opacity-60",
              )}
            >
              <input
                type="radio"
                name={name}
                value={status}
                checked={selected}
                onChange={() =>
                  submit(
                    () => services.validation.setReviewStatus(projectId, finding.id, status),
                    onChange,
                  )
                }
                className="sr-only"
              />
              {reviewStatusLabels[status].label}
            </label>
          );
        })}
      </div>
      {failure && (
        <div className="mt-2">
          <InlineError>{failure}</InlineError>
        </div>
      )}
    </fieldset>
  );
}
