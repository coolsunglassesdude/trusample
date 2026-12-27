"use client";

import { type FormEvent, useState } from "react";
import { Button } from "@/components/shared/button";
import { Field, TextArea } from "@/components/shared/form";
import { InlineError } from "@/components/shared/states";
import { useToast } from "@/components/shared/toast";
import { useSubmission } from "@/hooks/use-submission";
import { services } from "@/services";
import {
  type Explanation,
  FEEDBACK_RATINGS,
  type FeedbackRating,
  type RunExplanations,
} from "@/types";
import { cn } from "@/utils/cn";
import { formatDateTime } from "@/utils/format";
import { feedbackLabels } from "@/utils/labels";

interface FeedbackFormProps {
  projectId: string;
  explanation: Explanation;
  onChange: (next: RunExplanations) => void;
}

export function FeedbackForm({ projectId, explanation, onChange }: FeedbackFormProps) {
  const saved = explanation.feedback;
  const [rating, setRating] = useState<FeedbackRating | null>(saved?.rating ?? null);
  const [note, setNote] = useState(saved?.note ?? "");
  const { submit, saving, failure } = useSubmission();
  const showToast = useToast();
  const changed = rating !== null && (rating !== saved?.rating || note.trim() !== saved.note);

  function save(event: FormEvent) {
    event.preventDefault();
    if (!rating) return;
    submit(
      () => services.explanations.giveFeedback(projectId, explanation.id, { rating, note }),
      (next) => {
        showToast("Feedback saved");
        onChange(next);
      },
    );
  }

  return (
    <form onSubmit={save} aria-labelledby="feedback" className="border-t border-line pt-5">
      <h3 id="feedback" className="font-bold">
        Your feedback on version {explanation.version}
      </h3>
      <p className="mt-0.5 text-[13px] text-muted">
        Feedback is about the explanation. It does not change the finding.
      </p>
      <div role="group" aria-label="Rating" className="mt-3 flex flex-wrap gap-2">
        {FEEDBACK_RATINGS.map((option) => (
          <Button
            key={option}
            size="sm"
            aria-pressed={rating === option}
            onClick={() => setRating(option)}
            className={cn(
              rating === option && "border-brand-accent bg-brand-tint text-brand hover:bg-brand-tint",
            )}
          >
            {feedbackLabels[option]}
          </Button>
        ))}
      </div>
      {rating && (
        <div className="mt-4 space-y-3">
          <Field label="Note" optional>
            {(control) => (
              <TextArea
                {...control}
                value={note}
                maxLength={1000}
                onChange={(event) => setNote(event.target.value)}
              />
            )}
          </Field>
          {failure && <InlineError>{failure}</InlineError>}
          <div className="flex flex-wrap items-center gap-3">
            <Button type="submit" size="sm" variant="primary" busy={saving} disabled={!changed}>
              Save feedback
            </Button>
            {saved && !changed && (
              <p className="text-[13px] text-muted">Saved {formatDateTime(saved.givenAt)}</p>
            )}
          </div>
        </div>
      )}
    </form>
  );
}
