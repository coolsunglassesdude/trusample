import type { ActivityType } from "@/types";
import { findFileProblem, type UploadKind } from "@/utils/files";
import { ServiceError } from "../errors";
import type { MockDatabase } from "./database";

/** SIMULATED BACKEND. Helpers shared by the mock services when they write records. */

export function createId(prefix: string): string {
  return `${prefix}-${crypto.randomUUID().slice(0, 8)}`;
}

export function requireName(name: string): string {
  const trimmed = name.trim();
  if (!trimmed) throw new ServiceError("invalid", "Enter a name.");
  return trimmed;
}

/** Runs before anything is stored, so a call that skips the upload controls is refused too. */
export function requireUpload(file: File, kind: UploadKind): void {
  const problem = findFileProblem(file, kind);
  if (problem) throw new ServiceError("invalid", problem);
}

export function withActivity(
  db: MockDatabase,
  type: ActivityType,
  projectId: string,
  subject: string,
  occurredAt: string,
): MockDatabase {
  const event = { id: createId("act"), type, projectId, subject, occurredAt };
  return { ...db, activity: [event, ...db.activity] };
}
