import { REQUIREMENT_KINDS, typeIncludes, type ValidationSetup } from "@/types";
import { pluralize } from "@/utils/format";
import type { DatasetSelection, ValidationService } from "../contracts";
import { ServiceError } from "../errors";
import type { MockDatabase, RunRecord } from "./database";
import { requireFinding, selectResults } from "./findings";
import { countUndecided, loadWorkingCopy, requireVersion, selectMethodology } from "./preparation";
import { isGeneralCheck } from "./progress";
import { requireProject, selectDatasetVersions, selectRunDetails, selectRuns } from "./queries";
import { type FindingRecord, getSampleResult, unmappedVariable } from "./sample-findings";
import type { MockStore } from "./store";

/**
 * SIMULATED BACKEND. Stands in for the Python validation engine. It checks nothing: it replays
 * findings written for the sample tables, and refuses any other data instead of reporting
 * that nothing was wrong.
 */

interface Prepared {
  setup: ValidationSetup;
  variables: string[];
}

async function prepare(store: MockStore, selection: DatasetSelection): Promise<Prepared> {
  const { projectId, datasetId, version } = selection;
  const record = requireVersion(store.readDatabase(), selection);
  const copy = record.status === "processed" ? await loadWorkingCopy(store, record) : null;
  // Read again, because loading the copy gave other actions time to write.
  const db = store.readDatabase();
  const summary = selectDatasetVersions(db, projectId).find(
    (item) => item.datasetId === datasetId && item.version === version,
  );
  if (!summary) throw new ServiceError("not_found", "This dataset does not exist.");

  const columns = copy?.inspection?.columns.map((column) => column.name) ?? [];
  const { variables, ...choice } = selectMethodology(db, selection, columns);
  const requirements = db.requirements.filter(
    (item) =>
      item.documentId === choice.methodology?.documentId && item.decision === "confirmed",
  );
  const sample = getSampleResult(datasetId, version);

  let general: string | null = null;
  if (record.status === "processing") general = "This dataset is still being processed.";
  else if (copy?.error) general = copy.error;
  else if (!sample) {
    general =
      "Files you upload can be inspected but not validated yet, because the Python validation engine is not connected. Only the sample datasets in the demo can be run.";
  }

  let methodology = general;
  const undecided = countUndecided(choice.mappings);
  if (!methodology) {
    if (!choice.methodology) methodology = "No verified methodology applies to this experiment.";
    else if (undecided > 0) {
      methodology = `${pluralize(undecided, "column mapping")} still ${undecided === 1 ? "needs" : "need"} your decision.`;
    } else if (!choice.mappings.some((item) => item.status === "confirmed")) {
      methodology = "Map at least one column to the methodology first.";
    } else if (
      sample?.methodologyId !== choice.methodology.documentId ||
      requirements.some((item) => item.source === null)
    ) {
      methodology =
        "There are no sample results for this methodology, and the Python validation engine is not connected.";
    }
  }
  return {
    variables,
    setup: {
      ...choice,
      dataset: summary,
      coveredRequirements: REQUIREMENT_KINDS.filter((kind) =>
        requirements.some((item) => item.kind === kind),
      ),
      blocked: { general, methodology },
    },
  };
}

function nextRunId(db: MockDatabase): string {
  const highest = Math.max(0, ...db.runs.map((run) => Number(run.id.replace("VR-", ""))));
  return `VR-${String(highest + 1).padStart(4, "0")}`;
}

function replayFindings(
  { setup, variables }: Prepared,
  checks: RunRecord["checks"],
): FindingRecord[] {
  const { datasetId, version } = setup.dataset;
  const confirmed = setup.mappings.filter((item) => item.status === "confirmed");
  const mappedColumns = new Set(confirmed.map((item) => item.column));
  const mappedVariables = new Set(confirmed.map((item) => item.variable));
  const written = (getSampleResult(datasetId, version)?.findings ?? []).filter(
    ({ check, column }) =>
      isGeneralCheck(check) || column === null || mappedColumns.has(column),
  );
  const absent = variables
    .filter((variable) => !mappedVariables.has(variable))
    .map(unmappedVariable);
  return [...written, ...absent].filter((finding) => checks.includes(finding.check));
}

export const createValidation = (store: MockStore): ValidationService => ({
  async getSetup(selection) {
    await store.simulateRequest(() => undefined);
    return (await prepare(store, selection)).setup;
  },

  async start({ type, checks, ...selection }) {
    await store.simulateRequest(() => undefined);
    const prepared = await prepare(store, selection);
    const { setup } = prepared;
    for (const engine of ["general", "methodology"] as const) {
      const reason = setup.blocked[engine];
      if (reason && typeIncludes(type, engine)) throw new ServiceError("invalid", reason);
    }
    const enabled = checks.filter((check) =>
      isGeneralCheck(check)
        ? typeIncludes(type, "general")
        : typeIncludes(type, "methodology") &&
          setup.coveredRequirements.some((kind) => kind === check),
    );
    if (enabled.length === 0) throw new ServiceError("invalid", "Turn on at least one check.");

    const db = store.readDatabase();
    const { datasetId, version } = selection;
    const dataset = db.datasets.find((item) => item.id === datasetId);
    if (!dataset) throw new ServiceError("not_found", "This dataset does not exist.");
    const busy = db.runs.some(
      (run) =>
        run.datasetId === datasetId && run.datasetVersion === version && run.status === "running",
    );
    if (busy) throw new ServiceError("invalid", "This dataset version is already being validated.");

    const usesMethodology = typeIncludes(type, "methodology");
    const run: RunRecord = {
      id: nextRunId(db),
      projectId: dataset.projectId,
      experimentId: dataset.experimentId,
      datasetId,
      datasetVersion: version,
      methodologyId: usesMethodology ? (setup.methodology?.documentId ?? null) : null,
      type,
      checks: enabled,
      mappings: usesMethodology
        ? setup.mappings
            .filter((item) => item.status === "confirmed")
            .map(({ column, variable }) => ({ column, variable }))
        : [],
      status: "running",
      startedAt: new Date().toISOString(),
      completedAt: null,
      failureReason: null,
      findings: replayFindings(prepared, enabled),
    };
    const next = store.writeDatabase({ ...db, runs: [...db.runs, run] });
    return selectRunDetails(next, run.projectId, run.id);
  },

  getRun: (projectId, runId) =>
    store.simulateRequest(() => selectRunDetails(store.readDatabase(), projectId, runId)),

  listRuns: (projectId) =>
    store.simulateRequest(() => {
      const db = store.readDatabase();
      requireProject(db, projectId);
      return selectRuns(db, projectId);
    }),

  getResults: (projectId, runId) =>
    store.simulateRequest(() => selectResults(store.readDatabase(), projectId, runId)),

  async getAffectedRows(projectId, id) {
    const { record, rows } = await store.simulateRequest(() => {
      const db = store.readDatabase();
      const { run, finding } = requireFinding(db, projectId, id);
      const { datasetId, datasetVersion: version } = run;
      return { record: requireVersion(db, { projectId, datasetId, version }), rows: finding.rows };
    });
    const copy = await loadWorkingCopy(store, record);
    if (!copy.table) throw new ServiceError("unavailable", copy.error);
    const { table } = copy;
    return {
      columns: table.columns,
      rows: rows.slice(0, 200).map((number) => ({ number, values: table.rows[number - 1] })),
    };
  },

  setReviewStatus: (projectId, id, status) =>
    store.simulateRequest(() => {
      const db = store.readDatabase();
      const { run } = requireFinding(db, projectId, id);
      const others = db.reviews.filter((item) => item.findingId !== id);
      const next = store.writeDatabase({ ...db, reviews: [...others, { findingId: id, status }] });
      return selectResults(next, projectId, run.id);
    }),
});
