"use client";

import { useToast } from "@/components/shared/toast";
import { useSubmission } from "@/hooks/use-submission";
import { services } from "@/services";
import type { DocumentDetails, DocumentSummary } from "@/types";
import { saveFile } from "@/utils/files";

/** Actions available for a document from both its row and its detail panel. */
export function useDocumentActions(document: DocumentSummary) {
  const { id, projectId } = document;
  const { submit, saving, failure } = useSubmission();
  const showToast = useToast();

  return {
    busy: saving,
    failure,
    canReprocess: document.status !== "processing" && !document.verified,
    canDelete: document.runCount === 0,
    download: () =>
      submit(
        () => services.documents.downloadOriginal(projectId, id),
        (original) => saveFile(original.filename, original.content),
      ),
    reprocess: (onDone: (details: DocumentDetails) => void) =>
      submit(
        () => services.documents.reprocess(projectId, id),
        (details) => {
          showToast("Processing started");
          onDone(details);
        },
      ),
    remove: (onDone: () => void) =>
      submit(
        () => services.documents.remove(projectId, id),
        () => {
          showToast("Document deleted");
          onDone();
        },
      ),
  };
}
