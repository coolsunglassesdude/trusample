import type { FindingExplanations, ResearchPassage, RunExplanations } from "@/types";
import type { ExplanationService } from "../contracts";
import { ServiceError } from "../errors";
import { toWords } from "./column-names";
import type { ExplanationRecord, MockDatabase } from "./database";
import { requireFinding, selectResults } from "./findings";
import { createId, withActivity } from "./records";
import { SAMPLE_AUTHOR, writeSampleExplanation } from "./sample-explanations";
import type { MockStore } from "./store";

/**
 * SIMULATED BACKEND. Stands in for Claude with prewritten text. Explanations are saved with a
 * completion time slightly in the future, and count as "generating" until then.
 */
const EXPLANATION_MS = 900;

function selectStatus(db: MockDatabase, findingId: string): FindingExplanations {
  const now = Date.now();
  const saved = db.explanations.filter((item) => item.findingId === findingId);
  const versions = saved
    .filter((item) => Date.parse(item.generatedAt) <= now)
    .sort((a, b) => b.version - a.version);
  const failure = db.explanationFailures.find((item) => item.findingId === findingId);
  const base = { findingId, versions, failureReason: null };
  if (saved.length > versions.length || (failure && Date.parse(failure.failedAt) > now)) {
    return { ...base, status: "generating" };
  }
  if (failure) return { ...base, status: "failed", failureReason: failure.reason };
  return { ...base, status: versions.length > 0 ? "completed" : "not_generated" };
}

export function selectExplanations(
  db: MockDatabase,
  projectId: string,
  runId: string,
): RunExplanations {
  const results = selectResults(db, projectId, runId);
  return {
    ...results,
    explanations: results.findings.map((finding) => selectStatus(db, finding.id)),
  };
}

/** Passages that share a term with the finding's column. */
function relatedPassages(passages: ResearchPassage[], column: string | null): ResearchPassage[] {
  const words = new Set(column ? toWords(column) : []);
  return passages.flatMap((passage) => {
    const matchedTerms = passage.matchedTerms.filter((term) =>
      toWords(term).every((word) => words.has(word)),
    );
    return matchedTerms.length > 0 ? [{ ...passage, matchedTerms }] : [];
  });
}

export const createExplanations = (store: MockStore): ExplanationService => ({
  // Nothing is sent to anyone here, so there is nothing to agree to.
  getConsent: async () => null,
  giveConsent: async () => null,
  withdrawConsent: async () => null,

  get: (projectId, runId) =>
    store.simulateRequest(() => selectExplanations(store.readDatabase(), projectId, runId)),

  generate: (projectId, runId, findingIds) =>
    store.simulateRequest(() => {
      const db = store.readDatabase();
      const current = selectExplanations(db, projectId, runId);
      const requested = current.explanations.filter((item) => findingIds.includes(item.findingId));
      if (requested.length === 0) {
        throw new ServiceError("invalid", "Choose at least one finding to explain.");
      }
      if (requested.some((item) => item.status === "generating")) {
        throw new ServiceError("invalid", "These explanations are already being generated.");
      }

      const { dataset } = current.run;
      const researchSet = db.researchSets.find(
        (item) => item.datasetId === dataset.datasetId && item.version === dataset.version,
      );
      const now = Date.now();
      const failing = store.shouldFail("explanations");
      const explanations: ExplanationRecord[] = [];
      const failures: MockDatabase["explanationFailures"] = [];
      requested.forEach(({ findingId, versions }, index) => {
        const doneAt = new Date(now + (index + 1) * EXPLANATION_MS).toISOString();
        if (failing && index % 2 === 0) {
          failures.push({
            findingId,
            failedAt: doneAt,
            reason: "Claude did not return an explanation.",
          });
          return;
        }
        const { finding } = requireFinding(db, projectId, findingId);
        const passages = relatedPassages(researchSet?.passages ?? [], finding.column);
        explanations.push({
          ...writeSampleExplanation(finding, passages, researchSet !== undefined),
          id: createId("exp"),
          runId,
          findingId,
          version: (versions[0]?.version ?? 0) + 1,
          generatedAt: doneAt,
          generatedBy: SAMPLE_AUTHOR,
          passages,
          feedback: null,
        });
      });

      const retried = new Set(findingIds);
      const next = {
        ...db,
        explanations: [...db.explanations, ...explanations],
        explanationFailures: [
          ...db.explanationFailures.filter((item) => !retried.has(item.findingId)),
          ...failures,
        ],
      };
      const saved = store.writeDatabase(
        withActivity(
          next,
          "explanations_requested",
          projectId,
          runId,
          new Date(now).toISOString(),
        ),
      );
      return { ...selectExplanations(saved, projectId, runId), leftOut: 0 };
    }),

  giveFeedback: (projectId, explanationId, { rating, note }) =>
    store.simulateRequest(() => {
      const db = store.readDatabase();
      const runIds = new Set(
        db.runs.filter((run) => run.projectId === projectId).map((run) => run.id),
      );
      const target = db.explanations.find(
        (item) => item.id === explanationId && runIds.has(item.runId),
      );
      if (!target) throw new ServiceError("not_found", "This explanation does not exist.");
      const feedback = { rating, note: note.trim(), givenAt: new Date().toISOString() };
      const explanations = db.explanations.map((item) =>
        item.id === explanationId ? { ...item, feedback } : item,
      );
      const next = store.writeDatabase({ ...db, explanations });
      return selectExplanations(next, projectId, target.runId);
    }),
});
