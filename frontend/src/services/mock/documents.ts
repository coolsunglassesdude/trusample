import type { DocumentService } from "../contracts";
import { ServiceError } from "../errors";
import {
  type DocumentRecord,
  type MockDatabase,
  type RequirementRecord,
  readDatabase,
  writeDatabase,
} from "./database";
import { deleteFile, getOriginalFile, putFile } from "./file-store";
import { simulateRequest, simulateTransfer } from "./network";
import { processingDeadline } from "./processing";
import {
  requireDocument,
  requireProject,
  selectDocumentDetails,
  selectDocuments,
} from "./queries";
import { createId, requireUpload, withActivity } from "./records";

/** SIMULATED BACKEND. Project Brain documents and methodology review. */

function replaceDocument(db: MockDatabase, next: DocumentRecord): MockDatabase {
  return { ...db, documents: db.documents.map((item) => (item.id === next.id ? next : item)) };
}

/** Requirements can change only while a methodology version is waiting for review. */
function requireOpenReview(
  db: MockDatabase,
  projectId: string,
  documentId: string,
): DocumentRecord {
  const document = requireDocument(db, projectId, documentId);
  if (document.category !== "methodology" || document.status !== "needs_review") {
    throw new ServiceError("invalid", "This document is not open for review.");
  }
  return document;
}

export const mockDocuments: DocumentService = {
  list: (projectId) =>
    simulateRequest(() => {
      const db = readDatabase();
      requireProject(db, projectId);
      return selectDocuments(db, projectId);
    }),

  get: (projectId, documentId) =>
    simulateRequest(() => selectDocumentDetails(readDatabase(), projectId, documentId)),

  async upload({ projectId, category, experimentId, file }, onProgress) {
    requireUpload(file, category);
    await simulateTransfer(onProgress);
    const id = createId("doc");
    await putFile(id, file);

    const db = readDatabase();
    requireProject(db, projectId);
    const earlier = db.documents.filter(
      (item) =>
        item.projectId === projectId &&
        item.category === category &&
        item.experimentId === experimentId &&
        item.filename.toLowerCase() === file.name.toLowerCase(),
    );
    const now = new Date().toISOString();
    const document: DocumentRecord = {
      id,
      projectId,
      experimentId,
      category,
      filename: file.name,
      version: Math.max(0, ...earlier.map((item) => item.version)) + 1,
      sizeBytes: file.size,
      uploadedAt: now,
      status: "processing",
      failureReason: null,
      verified: category === "methodology" ? false : null,
      processingUntil: processingDeadline(),
    };
    const next = { ...db, documents: [...db.documents, document] };
    writeDatabase(withActivity(next, "document_uploaded", projectId, file.name, now));
    return document;
  },

  reprocess: (projectId, documentId) =>
    simulateRequest(() => {
      const db = readDatabase();
      const document = requireDocument(db, projectId, documentId);
      if (document.verified) {
        throw new ServiceError("invalid", "A verified methodology version cannot be reprocessed.");
      }
      const next = writeDatabase(
        replaceDocument(db, {
          ...document,
          status: "processing",
          failureReason: null,
          processingUntil: processingDeadline(),
        }),
      );
      return selectDocumentDetails(next, projectId, documentId);
    }),

  async remove(projectId, documentId) {
    await simulateRequest(() => {
      const db = readDatabase();
      const document = requireDocument(db, projectId, documentId);
      if (db.runs.some((run) => run.methodologyId === documentId)) {
        throw new ServiceError("invalid", "Validation runs refer to this document.");
      }
      const next = {
        ...db,
        documents: db.documents.filter((item) => item.id !== documentId),
        requirements: db.requirements.filter((item) => item.documentId !== documentId),
      };
      const now = new Date().toISOString();
      writeDatabase(withActivity(next, "document_deleted", projectId, document.filename, now));
    });
    await deleteFile(documentId);
  },

  async downloadOriginal(projectId, documentId) {
    const document = await simulateRequest(() =>
      requireDocument(readDatabase(), projectId, documentId),
    );
    return getOriginalFile(document.id, document.filename);
  },

  addRequirement: (projectId, documentId, input) =>
    simulateRequest(() => {
      const db = readDatabase();
      requireOpenReview(db, projectId, documentId);
      const statement = input.statement.trim();
      if (!statement) throw new ServiceError("invalid", "Describe the requirement.");
      const requirement: RequirementRecord = {
        id: createId("req"),
        documentId,
        kind: input.kind,
        statement,
        source: null,
        // Written by the researcher, so it needs no second confirmation.
        decision: "confirmed",
      };
      const next = writeDatabase({ ...db, requirements: [...db.requirements, requirement] });
      return selectDocumentDetails(next, projectId, documentId);
    }),

  decideRequirement: (projectId, documentId, requirementId, decision) =>
    simulateRequest(() => {
      const db = readDatabase();
      requireOpenReview(db, projectId, documentId);
      const next = writeDatabase({
        ...db,
        requirements: db.requirements.map((item) =>
          item.id === requirementId && item.documentId === documentId
            ? { ...item, decision }
            : item,
        ),
      });
      return selectDocumentDetails(next, projectId, documentId);
    }),

  verify: (projectId, documentId) =>
    simulateRequest(() => {
      const db = readDatabase();
      const document = requireOpenReview(db, projectId, documentId);
      const requirements = db.requirements.filter((item) => item.documentId === documentId);
      if (requirements.some((item) => item.decision === "pending")) {
        throw new ServiceError("invalid", "Decide on every requirement first.");
      }
      if (!requirements.some((item) => item.decision === "confirmed")) {
        throw new ServiceError("invalid", "Confirm at least one requirement first.");
      }
      const next = replaceDocument(db, { ...document, status: "processed", verified: true });
      const now = new Date().toISOString();
      const saved = writeDatabase(
        withActivity(
          next,
          "methodology_verified",
          projectId,
          `${document.filename} v${document.version}`,
          now,
        ),
      );
      return selectDocumentDetails(saved, projectId, documentId);
    }),
};
