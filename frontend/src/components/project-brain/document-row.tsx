"use client";

import { Download, FileText, RotateCw, Trash2 } from "lucide-react";
import { useState } from "react";
import { IconButton } from "@/components/shared/button";
import { InlineError } from "@/components/shared/states";
import type { DocumentSummary } from "@/types";
import { fileExtension } from "@/utils/files";
import { formatBytes, formatRelative } from "@/utils/format";
import { DeleteDocumentDialog } from "./delete-document-dialog";
import { DocumentStatusBadge } from "./document-status";
import { useDocumentActions } from "./use-document-actions";

interface DocumentRowProps {
  document: DocumentSummary;
  onOpen: () => void;
  onChanged: () => void;
}

export function DocumentRow({ document, onOpen, onChanged }: DocumentRowProps) {
  const [deleting, setDeleting] = useState(false);
  const actions = useDocumentActions(document);
  const name = `${document.filename} v${document.version}`;
  return (
    <li data-tour={`document-${document.id}`} className="py-3.5 last:pb-0">
      <div className="flex flex-wrap items-center justify-between gap-x-3 gap-y-2">
        <div className="flex min-w-0 flex-1 basis-56 gap-3">
          <FileText aria-hidden className="mt-0.5 size-4 shrink-0 text-muted" />
          <div className="min-w-0">
            <button
              type="button"
              onClick={onOpen}
              title={document.filename}
              className="block max-w-full truncate text-left font-semibold hover:text-brand hover:underline"
            >
              {document.filename}
            </button>
            <p className="text-[13px] text-muted">
              {fileExtension(document.filename).toUpperCase()}, v{document.version},{" "}
              {formatBytes(document.sizeBytes)}, {formatRelative(document.uploadedAt)}
            </p>
            <p className="truncate text-[13px] text-muted">
              {document.experimentName ?? "Whole project"}
            </p>
          </div>
        </div>
        <div className="flex items-center gap-1 pl-7 sm:pl-0">
          <span className="mr-1.5">
            <DocumentStatusBadge document={document} />
          </span>
          {document.status === "failed" && (
            <IconButton
              label={`Reprocess ${name}`}
              disabled={actions.busy}
              onClick={() => actions.reprocess(onChanged)}
            >
              <RotateCw aria-hidden className="size-4" />
            </IconButton>
          )}
          <IconButton
            label={`Download original of ${name}`}
            disabled={actions.busy}
            onClick={actions.download}
          >
            <Download aria-hidden className="size-4" />
          </IconButton>
          {actions.canDelete && (
            <IconButton label={`Delete ${name}`} onClick={() => setDeleting(true)}>
              <Trash2 aria-hidden className="size-4" />
            </IconButton>
          )}
        </div>
      </div>
      {actions.failure && (
        <div className="mt-2">
          <InlineError>{actions.failure}</InlineError>
        </div>
      )}
      <DeleteDocumentDialog
        open={deleting}
        document={document}
        onClose={() => setDeleting(false)}
        onDeleted={() => {
          setDeleting(false);
          onChanged();
        }}
      />
    </li>
  );
}
