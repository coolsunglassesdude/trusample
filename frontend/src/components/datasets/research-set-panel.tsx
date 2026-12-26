"use client";

import { BookOpenText } from "lucide-react";
import { Button } from "@/components/shared/button";
import { DetailPanel } from "@/components/shared/dialog";
import { EmptyState, InlineError } from "@/components/shared/states";
import { useSubmission } from "@/hooks/use-submission";
import { services } from "@/services";
import type { DatasetOverview, ResearchPassage } from "@/types";
import { formatDateTime, pluralize } from "@/utils/format";

interface ResearchSetPanelProps {
  open: boolean;
  onClose: () => void;
  overview: DatasetOverview;
  onChange: (next: DatasetOverview) => void;
}

export function ResearchSetPanel({ open, onClose, overview, onChange }: ResearchSetPanelProps) {
  const { dataset, methodology, researchSet } = overview;
  const { submit, saving, failure } = useSubmission();
  const prepare = () =>
    submit(
      () =>
        services.datasets.prepareResearchSet({
          datasetId: dataset.datasetId,
          version: dataset.version,
          methodologyId: methodology?.documentId ?? null,
        }),
      onChange,
    );

  return (
    <DetailPanel
      open={open}
      onClose={onClose}
      title="Research Set"
      description={
        <p className="text-muted">
          Passages from your research context, for AI explanations to draw on. They support an
          explanation and are never used as validation rules.
        </p>
      }
      footer={
        researchSet && (
          <div className="flex flex-wrap items-center justify-between gap-3">
            <p className="text-[13px] text-muted">
              {pluralize(researchSet.passages.length, "passage")}, prepared{" "}
              {formatDateTime(researchSet.preparedAt)}
            </p>
            <Button size="sm" busy={saving} onClick={prepare}>
              Prepare again
            </Button>
          </div>
        )
      }
    >
      <div className="space-y-4">
        {failure && <InlineError>{failure}</InlineError>}
        {!researchSet && (
          <EmptyState
            icon={BookOpenText}
            title="Not prepared yet"
            description="Find passages in this project's research context that relate to this dataset."
            action={
              <Button variant="primary" busy={saving} onClick={prepare}>
                Prepare Research Set
              </Button>
            }
          />
        )}
        {researchSet?.passages.length === 0 && (
          <EmptyState
            icon={BookOpenText}
            title="No passages found"
            description="Nothing relevant was found in this project's research context. Explanations will have no supporting passages."
          />
        )}
        {researchSet && researchSet.passages.length > 0 && (
          <ul className="divide-y divide-line">
            {researchSet.passages.map((passage) => (
              <Passage key={passage.id} passage={passage} />
            ))}
          </ul>
        )}
      </div>
    </DetailPanel>
  );
}

function Passage({ passage }: { passage: ResearchPassage }) {
  return (
    <li className="py-4 first:pt-0">
      <blockquote className="border-l-2 border-brand-accent pl-3">{passage.text}</blockquote>
      <p className="mt-2 font-semibold break-words">
        {passage.filename} v{passage.documentVersion}, {passage.source}
      </p>
      <p className="mt-0.5 text-[13px] text-muted">
        Relevance {Math.round(passage.relevance * 100)}%, matched on{" "}
        {passage.matchedTerms.join(", ")}
      </p>
    </li>
  );
}
