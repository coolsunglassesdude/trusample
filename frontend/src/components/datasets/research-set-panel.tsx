"use client";

import { BookOpenText } from "lucide-react";
import { Button } from "@/components/shared/button";
import { DetailPanel } from "@/components/shared/dialog";
import { Passage } from "@/components/shared/passage";
import { EmptyState, InlineError } from "@/components/shared/states";
import { useDemoMode } from "@/hooks/use-demo-mode";
import { useSubmission } from "@/hooks/use-submission";
import { services } from "@/services";
import type { DatasetOverview } from "@/types";
import { formatDateTime, pluralize } from "@/utils/format";

const noPassagesFound = {
  title: "No passages found",
  description:
    "Nothing relevant was found in this project's research context. Explanations will have no supporting passages.",
};

const notAnalysed = {
  title: "Research context not analysed yet",
  description:
    "Research documents you upload are stored, but their contents are not analysed yet. Document analysis will be available once the backend is connected. Until then, explanations will have no supporting passages.",
};

interface ResearchSetPanelProps {
  open: boolean;
  onClose: () => void;
  overview: DatasetOverview;
  onChange: (next: DatasetOverview) => void;
}

export function ResearchSetPanel({ open, onClose, overview, onChange }: ResearchSetPanelProps) {
  const { projectId, dataset, methodology, researchSet } = overview;
  const { submit, saving, failure } = useSubmission();
  const demo = useDemoMode();
  const prepare = () =>
    submit(
      () =>
        services.datasets.prepareResearchSet({
          projectId,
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
            // Only the demo has research context that can be searched. Uploaded documents are not read.
            {...(demo ? noPassagesFound : notAnalysed)}
          />
        )}
        {researchSet && researchSet.passages.length > 0 && (
          <ul className="divide-y divide-line">
            {researchSet.passages.map((passage) => (
              <Passage key={passage.id} projectId={overview.projectId} passage={passage} />
            ))}
          </ul>
        )}
      </div>
    </DetailPanel>
  );
}
