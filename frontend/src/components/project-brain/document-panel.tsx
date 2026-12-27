"use client";

import { Download, RotateCw, Trash2 } from "lucide-react";
import { useState } from "react";
import { Button } from "@/components/shared/button";
import { DetailPanel } from "@/components/shared/dialog";
import { ErrorState, InlineError, LoadingRegion, Skeleton } from "@/components/shared/states";
import { usePolling } from "@/hooks/use-polling";
import { useResource } from "@/hooks/use-resource";
import { services } from "@/services";
import type { DocumentDetails } from "@/types";
import { fileExtension } from "@/utils/files";
import { formatBytes, formatDateTime, pluralize } from "@/utils/format";
import { documentCategoryLabels, documentStatusLabels } from "@/utils/labels";
import { DeleteDocumentDialog } from "./delete-document-dialog";
import { DocumentStatusBadge } from "./document-status";
import { RequirementReview } from "./requirement-review";
import { useDocumentActions } from "./use-document-actions";

interface DocumentPanelProps {
  projectId: string;
  /** Null while the panel is closed. */
  documentId: string | null;
  onClose: () => void;
  onChanged: () => void;
}

export function DocumentPanel({ projectId, documentId, onClose, onChanged }: DocumentPanelProps) {
  const details = useResource(documentId && `document:${projectId}:${documentId}`, () =>
    services.documents.get(projectId, documentId ?? ""),
  );
  usePolling(details.data?.status === "processing", details.reload);
  const document = details.data;

  function handleChange(next: DocumentDetails) {
    details.replace(next);
    onChanged();
  }

  return (
    <DetailPanel
      open={documentId !== null}
      onClose={onClose}
      title={document?.filename ?? "Document"}
      description={document && <DocumentStatusBadge document={document} />}
      footer={
        document && (
          <DocumentActions
            document={document}
            onChange={handleChange}
            onDeleted={() => {
              onClose();
              onChanged();
            }}
          />
        )
      }
    >
      {details.status === "loading" && (
        <LoadingRegion label="Loading document">
          <Skeleton className="h-40" />
          <Skeleton className="h-56" />
        </LoadingRegion>
      )}
      {details.error && <ErrorState error={details.error} onRetry={details.reload} />}
      {document && (
        <div className="space-y-6">
          {document.failureReason && <InlineError>{document.failureReason}</InlineError>}
          <DocumentMetadata document={document} />
          {document.category === "methodology" && (
            <RequirementReview document={document} onChange={handleChange} />
          )}
          {document.category === "research_context" && (
            <p className="border-l-2 border-brand-accent pl-3 text-muted">
              This document supports AI explanations. It is never used as a validation rule.
            </p>
          )}
        </div>
      )}
    </DetailPanel>
  );
}

function DocumentMetadata({ document }: { document: DocumentDetails }) {
  const rows = [
    { label: "Category", value: documentCategoryLabels[document.category] },
    { label: "Applies to", value: document.experimentName ?? "Whole project" },
    { label: "Version", value: `v${document.version}` },
    {
      label: "File",
      value: `${fileExtension(document.filename).toUpperCase()}, ${formatBytes(document.sizeBytes)}`,
    },
    { label: "Uploaded", value: formatDateTime(document.uploadedAt) },
    { label: "Processing", value: documentStatusLabels[document.status].label },
  ];
  if (document.verified !== null) {
    rows.push({ label: "Verification", value: document.verified ? "Verified" : "Not verified" });
    rows.push({
      label: "Used by",
      value: document.runCount === 0 ? "No runs" : pluralize(document.runCount, "validation run"),
    });
  }
  return (
    <dl className="grid grid-cols-[7rem_minmax(0,1fr)] gap-x-4 gap-y-2">
      {rows.map((row) => (
        <div key={row.label} className="contents">
          <dt className="text-muted">{row.label}</dt>
          <dd className="font-semibold break-words">{row.value}</dd>
        </div>
      ))}
    </dl>
  );
}

function DocumentActions({
  document,
  onChange,
  onDeleted,
}: {
  document: DocumentDetails;
  onChange: (next: DocumentDetails) => void;
  onDeleted: () => void;
}) {
  const [deleting, setDeleting] = useState(false);
  const actions = useDocumentActions(document);
  return (
    <div className="space-y-3">
      {actions.failure && <InlineError>{actions.failure}</InlineError>}
      <div className="flex flex-wrap gap-2">
        <Button size="sm" disabled={actions.busy} onClick={actions.download}>
          <Download aria-hidden className="size-4" />
          Download original
        </Button>
        {actions.canReprocess && (
          <Button size="sm" disabled={actions.busy} onClick={() => actions.reprocess(onChange)}>
            <RotateCw aria-hidden className="size-4" />
            Reprocess
          </Button>
        )}
        {actions.canDelete && (
          <Button size="sm" disabled={actions.busy} onClick={() => setDeleting(true)}>
            <Trash2 aria-hidden className="size-4" />
            Delete
          </Button>
        )}
      </div>
      {!actions.canDelete && (
        <p className="text-[13px] text-muted">
          Validation runs refer to this version, so it stays on record and cannot be deleted.
        </p>
      )}
      <DeleteDocumentDialog
        open={deleting}
        document={document}
        onClose={() => setDeleting(false)}
        onDeleted={onDeleted}
      />
    </div>
  );
}
