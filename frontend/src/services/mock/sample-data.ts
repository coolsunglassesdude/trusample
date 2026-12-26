import type {
  ActivityType,
  DatasetFormat,
  DatasetVersion,
  FindingCounts,
  RequirementDecision,
  RequirementKind,
  ResearchDocument,
  RunStatus,
} from "@/types";
import type { MockDatabase, RequirementRecord, RunRecord } from "./database";

/**
 * SAMPLE DATA. Every project, file, run and count here is invented for demonstration.
 * None of it is a scientific result. The interface labels it as sample data.
 */
export function createSampleDatabase(now: Date = new Date()): MockDatabase {
  const daysAgo = (days: number) => new Date(now.getTime() - days * 86_400_000).toISOString();

  const projects: MockDatabase["projects"] = [
    {
      id: "prj-wheat-nitrogen",
      name: "Winter Wheat Nitrogen Response",
      description:
        "Compares grain yield and soil nitrate across graded nitrogen rates in field plots and a parallel pot study.",
      category: "Agriculture",
      status: "active",
      createdAt: daysAgo(96),
      updatedAt: daysAgo(0.2),
    },
    {
      id: "prj-zebrafish-locomotion",
      name: "Zebrafish Larval Locomotion",
      description:
        "Tracks movement of larvae through light and dark transitions, with a caffeine dose-response arm.",
      category: "Biology",
      status: "active",
      createdAt: daysAgo(61),
      updatedAt: daysAgo(2.1),
    },
    {
      id: "prj-estuary-survey",
      name: "Estuary Water Quality Survey",
      description:
        "Monthly transect sampling of salinity, turbidity and dissolved oxygen at twelve fixed stations.",
      category: "Environmental Science",
      status: "paused",
      createdAt: daysAgo(143),
      updatedAt: daysAgo(19),
    },
    {
      id: "prj-perovskite-stability",
      name: "Perovskite Film Stability",
      description:
        "Efficiency loss of perovskite films under controlled humidity, with and without encapsulation.",
      category: "Materials Science",
      status: "completed",
      createdAt: daysAgo(210),
      updatedAt: daysAgo(34),
    },
    {
      id: "prj-sleep-pilot",
      name: "Sleep Restriction Pilot",
      description: "",
      category: "Psychology",
      status: "active",
      createdAt: daysAgo(1.3),
      updatedAt: daysAgo(1.3),
    },
  ];

  const experiment = (
    id: string,
    projectId: string,
    name: string,
    description: string,
    days: number,
  ) => ({ id, projectId, name, description, createdAt: daysAgo(days) });

  const experiments = [
    experiment(
      "exp-wheat-field",
      "prj-wheat-nitrogen",
      "Field Trial: Graded Nitrogen Rates",
      "Five nitrogen rates in a randomised block design across four replicate blocks.",
      95,
    ),
    experiment(
      "exp-wheat-pot",
      "prj-wheat-nitrogen",
      "Greenhouse Pot Study",
      "Biomass response to the same nitrogen rates under controlled watering.",
      48,
    ),
    experiment(
      "exp-zebrafish-light",
      "prj-zebrafish-locomotion",
      "Light-Dark Transition Assay",
      "Distance moved per minute through alternating light and dark phases.",
      60,
    ),
    experiment(
      "exp-zebrafish-dose",
      "prj-zebrafish-locomotion",
      "Caffeine Dose Response",
      "Locomotor response across six caffeine concentrations and a vehicle control.",
      25,
    ),
    experiment(
      "exp-estuary-transect",
      "prj-estuary-survey",
      "Monthly Transect Sampling",
      "Surface and bottom water samples at twelve stations, collected on the ebb tide.",
      141,
    ),
    experiment(
      "exp-perovskite-humidity",
      "prj-perovskite-stability",
      "Humidity Ageing Series",
      "Power conversion efficiency logged at three relative humidity levels.",
      205,
    ),
    experiment(
      "exp-perovskite-encapsulation",
      "prj-perovskite-stability",
      "Encapsulation Comparison",
      "Glass-glass and polymer encapsulation against unprotected films.",
      120,
    ),
  ];

  const document = (
    id: string,
    projectId: string,
    experimentId: string | null,
    category: ResearchDocument["category"],
    filename: string,
    version: number,
    days: number,
    sizeKb: number,
    status: ResearchDocument["status"],
    verified: boolean | null,
    failureReason: string | null = null,
  ): ResearchDocument => ({
    id,
    projectId,
    experimentId,
    category,
    filename,
    version,
    sizeBytes: sizeKb * 1024,
    uploadedAt: daysAgo(days),
    status,
    failureReason,
    verified,
  });

  const documents = [
    document("doc-wheat-protocol", "prj-wheat-nitrogen", "exp-wheat-field", "methodology", "field-trial-protocol.pdf", 2, 80, 842, "processed", true),
    document("doc-wheat-pot-plan", "prj-wheat-nitrogen", "exp-wheat-pot", "methodology", "pot-study-sampling-plan.docx", 1, 0.2, 96, "needs_review", false),
    document("doc-wheat-review", "prj-wheat-nitrogen", null, "research_context", "nitrogen-uptake-literature-review.pdf", 1, 71, 2310, "processed", null),
    document("doc-wheat-notes", "prj-wheat-nitrogen", null, "research_context", "site-history-notes.docx", 1, 70, 58, "processed", null),
    document("doc-zebrafish-protocol", "prj-zebrafish-locomotion", "exp-zebrafish-light", "methodology", "locomotion-assay-protocol.pdf", 1, 58, 615, "processed", true),
    document("doc-zebrafish-dose", "prj-zebrafish-locomotion", "exp-zebrafish-dose", "methodology", "dose-range-design.pdf", 1, 24, 274, "processed", true),
    document("doc-zebrafish-background", "prj-zebrafish-locomotion", null, "research_context", "larval-behaviour-background.pdf", 1, 23, 1890, "processed", null),
    document("doc-estuary-procedure", "prj-estuary-survey", "exp-estuary-transect", "methodology", "transect-sampling-procedure.pdf", 3, 90, 1130, "processed", true),
    document("doc-estuary-probe", "prj-estuary-survey", null, "methodology", "turbidity-probe-specification.pdf", 1, 88, 5210, "failed", false, "No readable text was found. The file may be a scan."),
    document("doc-perovskite-protocol", "prj-perovskite-stability", "exp-perovskite-humidity", "methodology", "ageing-chamber-protocol.pdf", 1, 204, 488, "processed", true),
    document("doc-perovskite-design", "prj-perovskite-stability", "exp-perovskite-encapsulation", "methodology", "encapsulation-design.docx", 1, 119, 132, "processed", true),
    document("doc-perovskite-reference", "prj-perovskite-stability", null, "research_context", "degradation-reference-study.pdf", 1, 118, 3075, "processed", null),
  ];

  const requirement = (
    documentId: string,
    kind: RequirementKind,
    statement: string,
    source: string,
    decision: RequirementDecision = "confirmed",
  ) => ({ documentId, kind, statement, source, decision });

  const requirements: RequirementRecord[] = [
    requirement("doc-wheat-protocol", "sample_size", "20 plots: five nitrogen rates in four replicate blocks", "Page 2, Design"),
    requirement("doc-wheat-protocol", "required_variables", "Plot, block, nitrogen rate, grain yield and grain moisture", "Page 5, Records"),
    requirement("doc-wheat-protocol", "groups_conditions", "Nitrogen rates of 0, 60, 120, 180 and 240 kg/ha", "Page 3, Treatments"),
    requirement("doc-wheat-protocol", "measurement_units", "Grain yield in t/ha and grain moisture in %", "Page 5, Records"),
    requirement("doc-wheat-protocol", "expected_ranges", "Grain moisture between 10% and 20% at harvest", "Page 6, Quality checks"),
    requirement("doc-wheat-pot-plan", "sample_size", "30 pots: five nitrogen rates with six replicates", "Section 2.1", "pending"),
    requirement("doc-wheat-pot-plan", "required_variables", "Pot, nitrogen rate, shoot dry mass and root dry mass", "Section 3.4", "pending"),
    requirement("doc-wheat-pot-plan", "measurement_units", "Dry mass in g", "Section 3.4", "pending"),
    requirement("doc-wheat-pot-plan", "experiment_duration", "Harvest 42 days after sowing", "Section 4", "pending"),
    requirement("doc-zebrafish-protocol", "sample_size", "48 larvae per clutch", "Page 2, Animals"),
    requirement("doc-zebrafish-protocol", "groups_conditions", "Alternating light and dark phases", "Page 3, Assay"),
    requirement("doc-zebrafish-protocol", "measurement_frequency", "Distance moved recorded once per minute", "Page 4, Tracking"),
    requirement("doc-zebrafish-dose", "groups_conditions", "Six caffeine concentrations and one vehicle control", "Page 1, Design"),
    requirement("doc-zebrafish-dose", "measurement_units", "Caffeine concentration in mg/L", "Page 2, Dosing"),
    requirement("doc-estuary-procedure", "sample_size", "Twelve fixed stations on every survey", "Section 1.2"),
    requirement("doc-estuary-procedure", "measurement_frequency", "One survey per month on the ebb tide", "Section 2"),
    requirement("doc-perovskite-protocol", "groups_conditions", "Three relative humidity levels", "Page 2, Conditions"),
    requirement("doc-perovskite-protocol", "measurement_units", "Power conversion efficiency in %", "Page 3, Logging"),
    requirement("doc-perovskite-design", "groups_conditions", "Glass-glass, polymer and unprotected films", "Section 1"),
  ].map((item, index) => ({ ...item, id: `req-${index + 1}` }));

  const datasets: MockDatabase["datasets"] = [
    { id: "ds-wheat-yield", projectId: "prj-wheat-nitrogen", experimentId: "exp-wheat-field", name: "Grain Yield by Plot", description: "" },
    { id: "ds-wheat-soil", projectId: "prj-wheat-nitrogen", experimentId: "exp-wheat-field", name: "Soil Nitrate Cores", description: "" },
    { id: "ds-wheat-pot", projectId: "prj-wheat-nitrogen", experimentId: "exp-wheat-pot", name: "Pot Biomass Harvest", description: "" },
    { id: "ds-zebrafish-track", projectId: "prj-zebrafish-locomotion", experimentId: "exp-zebrafish-light", name: "Locomotion Tracking Export", description: "" },
    { id: "ds-zebrafish-dose", projectId: "prj-zebrafish-locomotion", experimentId: "exp-zebrafish-dose", name: "Dose Response Summary", description: "" },
    { id: "ds-estuary-water", projectId: "prj-estuary-survey", experimentId: "exp-estuary-transect", name: "Transect Water Samples", description: "" },
    { id: "ds-perovskite-log", projectId: "prj-perovskite-stability", experimentId: "exp-perovskite-humidity", name: "Film Efficiency Log", description: "" },
    { id: "ds-perovskite-encapsulation", projectId: "prj-perovskite-stability", experimentId: "exp-perovskite-encapsulation", name: "Encapsulation Readings", description: "" },
  ];

  const datasetVersion = (
    datasetId: string,
    version: number,
    filename: string,
    format: DatasetFormat,
    sizeKb: number,
    days: number,
  ): DatasetVersion => ({
    datasetId,
    version,
    filename,
    format,
    sizeBytes: sizeKb * 1024,
    uploadedAt: daysAgo(days),
    status: "processed",
  });

  const datasetVersions = [
    datasetVersion("ds-wheat-yield", 1, "grain_yield_plots.csv", "csv", 14, 12),
    datasetVersion("ds-wheat-yield", 2, "grain_yield_plots_rev.csv", "csv", 15, 4),
    datasetVersion("ds-wheat-soil", 1, "soil_nitrate_cores.xlsx", "xlsx", 41, 9),
    datasetVersion("ds-wheat-pot", 1, "pot_biomass.csv", "csv", 6, 1.1),
    datasetVersion("ds-zebrafish-track", 1, "tracking_export.csv", "csv", 2240, 6),
    datasetVersion("ds-zebrafish-dose", 1, "dose_response.xlsx", "xlsx", 28, 2.1),
    datasetVersion("ds-estuary-water", 1, "transect_samples.csv", "csv", 87, 20),
    datasetVersion("ds-perovskite-log", 1, "film_efficiency.csv", "csv", 310, 150),
    datasetVersion("ds-perovskite-log", 2, "film_efficiency_full.csv", "csv", 642, 60),
    datasetVersion("ds-perovskite-encapsulation", 1, "encapsulation_readings.xlsx", "xlsx", 53, 40),
  ];

  const run = (
    id: string,
    datasetId: string,
    datasetVersion: number,
    methodologyId: string,
    days: number,
    status: RunStatus,
    counts: [error: number, warning: number, information: number, needsReview: number] | null,
    openFindings: number,
  ): RunRecord => {
    const dataset = datasets.find((item) => item.id === datasetId)!;
    const findingCounts: FindingCounts | null = counts && {
      error: counts[0],
      warning: counts[1],
      information: counts[2],
      needs_review: counts[3],
    };
    return {
      id,
      projectId: dataset.projectId,
      experimentId: dataset.experimentId,
      datasetId,
      datasetVersion,
      methodologyId,
      status,
      startedAt: daysAgo(days),
      findingCounts,
      openFindings,
    };
  };

  const runs = [
    run("VR-0001", "ds-perovskite-log", 1, "doc-perovskite-protocol", 149, "completed", [3, 5, 2, 1], 0),
    run("VR-0002", "ds-perovskite-log", 2, "doc-perovskite-protocol", 59, "completed", [0, 2, 3, 0], 0),
    run("VR-0003", "ds-perovskite-encapsulation", 1, "doc-perovskite-design", 39, "completed", [0, 1, 1, 0], 0),
    run("VR-0004", "ds-estuary-water", 1, "doc-estuary-procedure", 19, "completed", [1, 4, 2, 2], 5),
    run("VR-0005", "ds-wheat-yield", 1, "doc-wheat-protocol", 11.8, "completed", [4, 6, 3, 2], 9),
    run("VR-0006", "ds-zebrafish-track", 1, "doc-zebrafish-protocol", 5.2, "failed", null, 0),
    run("VR-0007", "ds-zebrafish-track", 1, "doc-zebrafish-protocol", 5.1, "completed", [0, 3, 4, 1], 4),
    run("VR-0008", "ds-wheat-yield", 2, "doc-wheat-protocol", 3.6, "completed", [1, 3, 3, 2], 6),
  ];

  // Activity is derived from the records above so the two can never disagree.
  const event = (type: ActivityType, projectId: string, subject: string, occurredAt: string) => ({
    type,
    projectId,
    subject,
    occurredAt,
  });

  const activity = [
    ...projects.map((item) => event("project_created", item.id, item.name, item.createdAt)),
    ...experiments.map((item) =>
      event("experiment_added", item.projectId, item.name, item.createdAt),
    ),
    ...documents.map((item) =>
      event("document_uploaded", item.projectId, item.filename, item.uploadedAt),
    ),
    ...datasetVersions.map((item) => {
      const dataset = datasets.find((candidate) => candidate.id === item.datasetId)!;
      return event(
        "dataset_registered",
        dataset.projectId,
        `${dataset.name} v${item.version}`,
        item.uploadedAt,
      );
    }),
    ...runs.map((item) =>
      event(
        item.status === "failed" ? "validation_failed" : "validation_completed",
        item.projectId,
        item.id,
        item.startedAt,
      ),
    ),
  ].map((item, index) => ({ ...item, id: `act-${index + 1}` }));

  return {
    projects,
    experiments,
    documents,
    requirements,
    datasets,
    datasetVersions,
    runs,
    activity,
  };
}
