import type { DocumentService } from "../contracts";
import { ServiceError } from "../errors";
import type { DocumentRecord, MockDatabase, RequirementRecord } from "./database";
import { processingDeadline } from "./processing";
import {
  requireDocument,
  requireProject,
  selectDocumentDetails,
  selectDocuments,
} from "./queries";
import { createId, requireUpload, withActivity } from "./records";
import type { MockStore } from "./store";

/** SIMULATED BACKEND. Project Brain documents and methodology review. */

/** As in `backend/app/documents/service.py`. */
const MAX_CONFIRMED_REQUIREMENTS = 200;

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

/** For one more confirmed requirement. */
function requireRoom(db: MockDatabase, documentId: string): void {
  const confirmed = db.requirements.filter(
    (item) => item.documentId === documentId && item.decision === "confirmed",
  );
  if (confirmed.length >= MAX_CONFIRMED_REQUIREMENTS) {
    throw new ServiceError(
      "invalid",
      `A document can have up to ${MAX_CONFIRMED_REQUIREMENTS} confirmed requirements. Reject one first.`,
    );
  }
}

export const createDocuments = (store: MockStore): DocumentService => ({
  list: (projectId) =>
    store.simulateRequest(() => {
      const db = store.readDatabase();
      requireProject(db, projectId);
      return selectDocuments(db, projectId);
    }),

  get: (projectId, documentId) =>
    store.simulateRequest(() => selectDocumentDetails(store.readDatabase(), projectId, documentId)),

  async upload({ projectId, category, experimentId, file }, onProgress) {
    requireUpload(file, category);
    await store.simulateTransfer(onProgress);
    const id = createId("doc");
    await store.putFile(id, file);

    const db = store.readDatabase();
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
    store.writeDatabase(withActivity(next, "document_uploaded", projectId, file.name, now));
    return document;
  },

  reprocess: (projectId, documentId) =>
    store.simulateRequest(() => {
      const db = store.readDatabase();
      const document = requireDocument(db, projectId, documentId);
      if (document.verified) {
        throw new ServiceError("invalid", "A verified methodology version cannot be reprocessed.");
      }
      const next = store.writeDatabase(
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
    await store.simulateRequest(() => {
      const db = store.readDatabase();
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
      store.writeDatabase(
        withActivity(next, "document_deleted", projectId, document.filename, now),
      );
    });
    await store.deleteFile(documentId);
  },

  async downloadOriginal(projectId, documentId) {
    const document = await store.simulateRequest(() =>
      requireDocument(store.readDatabase(), projectId, documentId),
    );
    return store.getOriginalFile(document.id, document.filename);
  },

  addRequirement: (projectId, documentId, input) =>
    store.simulateRequest(() => {
      const db = store.readDatabase();
      requireOpenReview(db, projectId, documentId);
      const statement = input.statement.trim();
      if (!statement) throw new ServiceError("invalid", "Describe the requirement.");
      requireRoom(db, documentId);
      const requirement: RequirementRecord = {
        id: createId("req"),
        documentId,
        kind: input.kind,
        statement,
        source: null,
        // Written by the researcher, so it needs no second confirmation.
        decision: "confirmed",
      };
      const next = store.writeDatabase({ ...db, requirements: [...db.requirements, requirement] });
      return selectDocumentDetails(next, projectId, documentId);
    }),

  decideRequirement: (projectId, documentId, requirementId, decision) =>
    store.simulateRequest(() => {
      const db = store.readDatabase();
      requireOpenReview(db, projectId, documentId);
      const current = db.requirements.find(
        (item) => item.id === requirementId && item.documentId === documentId,
      );
      if (decision === "confirmed" && current?.decision !== "confirmed") {
        requireRoom(db, documentId);
      }
      const next = store.writeDatabase({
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
    store.simulateRequest(() => {
      const db = store.readDatabase();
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
      const saved = store.writeDatabase(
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
});
