import type { Finding, RunResults } from "@/types";
import { GENERAL_CHECKS } from "@/types";
import { ServiceError } from "../errors";
import type { MockDatabase, RunRecord } from "./database";
import { findingId } from "./progress";
import { selectRunDetails, toMethodologyRef } from "./queries";
import { type FindingRecord, generalRules } from "./sample-findings";

/** SIMULATED BACKEND. Joins the stored findings with the researcher's review statuses. */

/** Findings of an unfinished run stay hidden, as they would be with a real engine. */
export function requireFinding(
  db: MockDatabase,
  projectId: string,
  id: string,
): { run: RunRecord; finding: FindingRecord } {
  for (const run of db.runs) {
    if (run.projectId !== projectId || run.status !== "completed") continue;
    const finding = run.findings.find((_, index) => findingId(run, index) === id);
    if (finding) return { run, finding };
  }
  throw new ServiceError("not_found", "This finding does not exist.");
}

export function selectResults(db: MockDatabase, projectId: string, runId: string): RunResults {
  const details = selectRunDetails(db, projectId, runId);
  const record = db.runs.find((item) => item.id === runId);
  const experiment = db.experiments.find((item) => item.id === details.experimentId);
  const findings = record?.status === "completed" ? record.findings : [];
  return {
    run: details,
    experimentName: experiment?.name ?? "Unknown experiment",
    findings: findings.map((finding, index) => toFinding(db, details.id, finding, index)),
  };
}

function toFinding(
  db: MockDatabase,
  runId: string,
  record: FindingRecord,
  index: number,
): Finding {
  const id = findingId({ id: runId }, index);
  const reviewStatus = db.reviews.find((item) => item.findingId === id)?.status ?? "not_reviewed";
  const common = { ...record, id, runId, reviewStatus };
  const general = GENERAL_CHECKS.find((check) => check === record.check);
  if (general) {
    return { ...common, engine: "general", rule: generalRules[general], requirement: null };
  }
  const run = db.runs.find((item) => item.id === runId);
  // Verified documents are locked, so the requirement still reads as it did during the run.
  const requirement = db.requirements.find(
    (item) =>
      item.documentId === run?.methodologyId &&
      item.kind === record.check &&
      item.decision === "confirmed",
  );
  const methodology = toMethodologyRef(
    db.documents.find((item) => item.id === run?.methodologyId),
  );
  return {
    ...common,
    engine: "methodology",
    rule: "Compares the dataset with a requirement you verified.",
    requirement:
      requirement && methodology
        ? { statement: requirement.statement, source: requirement.source, methodology }
        : null,
  };
}
