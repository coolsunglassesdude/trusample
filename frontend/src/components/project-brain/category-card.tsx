"use client";

import { useState } from "react";
import { Card } from "@/components/shared/card";
import { Field, Select } from "@/components/shared/form";
import { UploadArea } from "@/components/shared/upload-area";
import { UploadQueue } from "@/components/shared/upload-queue";
import { useUploadQueue } from "@/hooks/use-upload-queue";
import { services } from "@/services";
import type { DocumentCategory, DocumentSummary, Experiment, ResearchDocument } from "@/types";
import { pluralize } from "@/utils/format";
import { documentCategoryLabels } from "@/utils/labels";
import { DocumentRow } from "./document-row";

const categories: Record<
  DocumentCategory,
  { description: string; examples: string; rule: string; extensions: string[] }
> = {
  methodology: {
    description: "Protocols and plans that define how the experiment should have been run.",
    examples: "Sampling plans, measurement procedures, instrument specifications",
    rule: "Requirements become validation rules only after you verify them.",
    extensions: ["pdf", "docx", "txt"],
  },
  research_context: {
    description: "Background material that helps explain findings.",
    examples: "Published papers, literature reviews, research notes",
    rule: "Supports explanations only. It never becomes a validation rule.",
    extensions: ["pdf", "docx", "txt", "csv", "xlsx"],
  },
};

interface DocumentCategoryCardProps {
  projectId: string;
  category: DocumentCategory;
  experiments: Experiment[];
  /** Documents in this category before filters. */
  total: number;
  documents: DocumentSummary[];
  onOpen: (documentId: string) => void;
  onChanged: () => void;
}

export function DocumentCategoryCard({
  projectId,
  category,
  experiments,
  total,
  documents,
  onOpen,
  onChanged,
}: DocumentCategoryCardProps) {
  const details = categories[category];
  const title = documentCategoryLabels[category];
  const [experimentId, setExperimentId] = useState("");
  const queue = useUploadQueue<string | null, ResearchDocument>({
    upload: (file, target, onProgress) =>
      services.documents.upload({ projectId, category, experimentId: target, file }, onProgress),
    onUploaded: onChanged,
  });
  // Uploaded files move to the list below, so the queue keeps only unfinished ones.
  const unfinished = queue.items.filter((item) => item.status !== "uploaded");

  return (
    <Card className="min-w-0 p-5">
      <section aria-labelledby={`category-${category}`}>
        <div className="flex items-start justify-between gap-3">
          <h2 id={`category-${category}`} className="text-base leading-snug font-bold">
            {title}
          </h2>
          <span className="shrink-0 text-[13px] font-semibold text-muted">
            {pluralize(total, "document")}
          </span>
        </div>
        <p className="mt-1 text-muted">{details.description}</p>
        <p className="mt-1 text-[13px] text-muted">{details.examples}.</p>
        <p className="mt-3 border-l-2 border-brand-accent pl-3 text-[13px] font-semibold">
          {details.rule}
        </p>

        <div className="mt-5 space-y-3">
          <Field label="New uploads apply to">
            {(control) => (
              <Select
                {...control}
                value={experimentId}
                onChange={(event) => setExperimentId(event.target.value)}
                options={[
                  { value: "", label: "Whole project" },
                  ...experiments.map((item) => ({ value: item.id, label: item.name })),
                ]}
              />
            )}
          </Field>
          <UploadArea
            label={`Upload to ${title}`}
            extensions={details.extensions}
            onFiles={(files) =>
              queue.add(files.map((file) => ({ file, input: experimentId || null })))
            }
          />
          <UploadQueue
            label={`${title} uploads`}
            rows={unfinished}
            onRetry={queue.retry}
            onRemove={queue.remove}
          />
        </div>

        {documents.length === 0 ? (
          <p className="mt-5 border-t border-line pt-5 text-center text-muted">
            {total === 0 ? "No documents uploaded yet." : "No documents match these filters."}
          </p>
        ) : (
          <ul aria-label={`${title} documents`} className="mt-5 divide-y divide-line border-t border-line">
            {documents.map((document) => (
              <DocumentRow
                key={document.id}
                document={document}
                onOpen={() => onOpen(document.id)}
                onChanged={onChanged}
              />
            ))}
          </ul>
        )}
      </section>
    </Card>
  );
}
