"use client";

import { ConfirmDialog } from "@/components/shared/dialog";
import type { DocumentSummary } from "@/types";
import { useDocumentActions } from "./use-document-actions";

interface DeleteDocumentDialogProps {
  open: boolean;
  document: DocumentSummary;
  onClose: () => void;
  onDeleted: () => void;
}

export function DeleteDocumentDialog({
  open,
  document,
  onClose,
  onDeleted,
}: DeleteDocumentDialogProps) {
  const actions = useDocumentActions(document);
  return (
    <ConfirmDialog
      open={open}
      title="Delete this document?"
      description={`${document.filename} v${document.version}, its original file and any requirements taken from it will be removed. This cannot be undone.`}
      confirmLabel="Delete document"
      busy={actions.busy}
      error={actions.failure}
      onConfirm={() => actions.remove(onDeleted)}
      onCancel={onClose}
    />
  );
}
