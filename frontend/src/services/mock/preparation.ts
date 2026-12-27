import type {
  ColumnMapping,
  DatasetInspection,
  DatasetOverview,
  MethodologyRef,
  PreparationEntry,
  ReadinessItem,
  ResearchSet,
} from "@/types";
import { pluralize } from "@/utils/format";
import type { DatasetSelection } from "../contracts";
import { ServiceError } from "../errors";
import { listVariables, proposeMappings } from "./column-names";
import type { DatasetVersionRecord, MockDatabase } from "./database";
import { selectDatasetVersions, toMethodologyRef } from "./queries";
import { createSampleTable, versionKey } from "./sample-tables";
import type { MockStore } from "./store";
import { inspectTable, parseCsv, type Table } from "./table";

/** SIMULATED BACKEND. Inspection, column mapping and readiness of one dataset version. */

const MAX_READ_MB = 5;

export type WorkingCopy =
  | { table: Table; inspection: DatasetInspection; error?: undefined }
  | { table?: undefined; inspection?: undefined; error: string };

const workingCopies = new Map<string, WorkingCopy>();

export type VersionSelection = Omit<DatasetSelection, "methodologyId">;

export function requireVersion(
  db: MockDatabase,
  { projectId, datasetId, version }: VersionSelection,
): DatasetVersionRecord {
  const dataset = db.datasets.find(
    (item) => item.id === datasetId && item.projectId === projectId,
  );
  const record = db.datasetVersions.find(
    (item) => item.datasetId === dataset?.id && item.version === version,
  );
  if (!record) throw new ServiceError("not_found", "This dataset version does not exist.");
  return record;
}

async function readTable(
  store: MockStore,
  record: DatasetVersionRecord,
): Promise<Table | string> {
  const sample = createSampleTable(record.datasetId, record.version);
  if (sample) return sample;
  if (record.format !== "csv") {
    return "Excel workbooks cannot be read until the backend is connected. Upload a CSV version to inspect it now.";
  }
  if (record.sizeBytes > MAX_READ_MB * 1024 * 1024) {
    return `Files over ${MAX_READ_MB} MB cannot be read until the backend is connected.`;
  }
  const file = await store.readStoredFile(record.fileKey ?? "");
  if (!file) return "The original file is no longer stored in this browser.";
  return (
    parseCsv(await file.text()) ??
    "No table was found. The file needs a header row and at least one data row."
  );
}

/** Works on a copy held in memory. The stored original is only ever read. */
export async function loadWorkingCopy(
  store: MockStore,
  record: DatasetVersionRecord,
): Promise<WorkingCopy> {
  const key = `${versionKey(record.datasetId, record.version)}:${record.fileKey ?? "sample"}`;
  const cached = workingCopies.get(key);
  if (cached) return cached;
  const result = await readTable(store, record);
  const copy: WorkingCopy =
    typeof result === "string"
      ? { error: result }
      : { table: result, inspection: inspectTable(result) };
  workingCopies.set(key, copy);
  return copy;
}

interface MethodologyChoice {
  methodologies: MethodologyRef[];
  methodology: MethodologyRef | null;
  unverifiedMethodology: MethodologyRef | null;
  variables: string[];
  mappings: ColumnMapping[];
}

/** Without a request, prefers the methodology used last, then the closest match by name. */
export function selectMethodology(
  db: MockDatabase,
  { datasetId, version, methodologyId }: DatasetSelection,
  columns: string[],
): MethodologyChoice {
  const dataset = db.datasets.find((item) => item.id === datasetId);
  const applicable = db.documents
    .filter(
      (item) =>
        item.category === "methodology" &&
        item.projectId === dataset?.projectId &&
        (item.experimentId === null || item.experimentId === dataset.experimentId),
    )
    .sort((a, b) => b.uploadedAt.localeCompare(a.uploadedAt));

  const options = applicable
    .filter((item) => item.verified)
    .map((document) => {
      const variables = db.requirements
        .filter(
          (item) =>
            item.documentId === document.id &&
            item.kind === "required_variables" &&
            item.decision === "confirmed",
        )
        .flatMap((item) => listVariables(item.statement));
      const decided = new Map(
        db.mappings
          .filter(
            (item) =>
              item.datasetId === datasetId &&
              item.version === version &&
              item.methodologyId === document.id,
          )
          .map((item) => [item.column, item.variable]),
      );
      return { document, variables, mappings: proposeMappings(columns, variables, decided) };
    });

  const matches = (option: (typeof options)[number]) =>
    option.mappings.filter((item) => item.variable).length;
  const lastUsed =
    db.mappings.findLast((item) => item.datasetId === datasetId && item.version === version) ??
    db.runs.findLast((run) => run.datasetId === datasetId && run.methodologyId);
  const chosen =
    options.find((item) => item.document.id === methodologyId) ??
    options.find((item) => item.document.id === lastUsed?.methodologyId) ??
    options.toSorted((a, b) => matches(b) - matches(a))[0];

  return {
    methodologies: options.flatMap((item) => toMethodologyRef(item.document) ?? []),
    methodology: toMethodologyRef(chosen?.document),
    unverifiedMethodology: toMethodologyRef(
      applicable.find((item) => item.status === "needs_review"),
    ),
    variables: chosen?.variables ?? [],
    mappings:
      chosen?.mappings ?? columns.map((column) => ({ column, variable: null, status: "unmapped" })),
  };
}

export function countUndecided(mappings: ColumnMapping[]): number {
  return mappings.filter((item) => item.status === "suggested" || item.status === "needs_review")
    .length;
}

function selectLog(
  db: MockDatabase,
  record: DatasetVersionRecord,
  inspection: DatasetInspection | null,
): PreparationEntry[] {
  const automatic: Pick<PreparationEntry, "kind" | "description">[] = inspection
    ? [
        { kind: "system", description: `Created a working copy of ${record.filename}` },
        {
          kind: "system",
          description: `Read ${pluralize(inspection.rowCount, "row")} and ${pluralize(inspection.columns.length, "column")}`,
        },
        {
          kind: "not_performed",
          description: `Missing values were not filled in (${inspection.missingValues} found)`,
        },
        {
          kind: "not_performed",
          description: `Repeated rows were not removed (${inspection.duplicateRows} found)`,
        },
        { kind: "not_performed", description: "Units were not converted" },
        { kind: "not_performed", description: "Unusual values were not corrected" },
      ]
    : [];
  return [
    ...automatic.map((entry, index) => ({
      ...entry,
      id: `auto-${index}`,
      occurredAt: record.uploadedAt,
    })),
    ...db.preparationLog.filter(
      (item) => item.datasetId === record.datasetId && item.version === record.version,
    ),
  ];
}

function describeReadiness(
  inspection: DatasetInspection | null,
  { methodology, mappings, unverifiedMethodology }: MethodologyChoice,
  researchSet: ResearchSet | null,
): ReadinessItem[] {
  const undecided = countUndecided(mappings);
  const confirmed = mappings.filter((item) => item.status === "confirmed").length;
  let mappingDetail = `${pluralize(confirmed, "column")} confirmed`;
  if (!methodology) mappingDetail = "Needs verified methodology";
  else if (undecided > 0) mappingDetail = `${pluralize(undecided, "column")} waiting for you`;

  let methodologyDetail = "None applies to this experiment";
  if (methodology) methodologyDetail = `${methodology.filename} v${methodology.version}`;
  else if (unverifiedMethodology) {
    methodologyDetail = `${unverifiedMethodology.filename} is not verified yet`;
  }
  return [
    {
      step: "inspection",
      complete: inspection !== null,
      detail: inspection
        ? `${pluralize(inspection.columns.length, "column")} inspected`
        : "Not available for this file",
    },
    {
      step: "mappings",
      complete: methodology !== null && undecided === 0 && confirmed > 0,
      detail: mappingDetail,
    },
    {
      step: "preparation",
      complete: inspection !== null,
      detail: inspection ? "Working copy created, no values changed" : "No working copy",
    },
    { step: "methodology", complete: methodology !== null, detail: methodologyDetail },
    {
      step: "research_set",
      complete: researchSet !== null,
      detail: researchSet
        ? pluralize(researchSet.passages.length, "passage")
        : "Not prepared yet",
    },
  ];
}

export function buildOverview(
  db: MockDatabase,
  selection: DatasetSelection,
  copy: WorkingCopy | null,
): DatasetOverview {
  const { datasetId, version } = selection;
  const record = requireVersion(db, selection);
  const dataset = db.datasets.find((item) => item.id === datasetId);
  const versions = dataset
    ? selectDatasetVersions(db, dataset.projectId).filter((item) => item.datasetId === datasetId)
    : [];
  const summary = versions.find((item) => item.version === version);
  if (!dataset || !summary) throw new ServiceError("not_found", "This dataset does not exist.");

  const inspection = copy?.inspection ?? null;
  const choice = selectMethodology(
    db,
    selection,
    inspection?.columns.map((column) => column.name) ?? [],
  );
  const stored = db.researchSets.find(
    (item) => item.datasetId === datasetId && item.version === version,
  );
  const researchSet = stored ? { preparedAt: stored.preparedAt, passages: stored.passages } : null;
  return {
    ...choice,
    dataset: summary,
    projectId: dataset.projectId,
    description: dataset.description,
    versions: versions.map((item) => item.version).sort((a, b) => b - a),
    inspection,
    inspectionError: copy?.error ?? null,
    log: selectLog(db, record, inspection),
    researchSet,
    readiness: describeReadiness(inspection, choice, researchSet),
  };
}
