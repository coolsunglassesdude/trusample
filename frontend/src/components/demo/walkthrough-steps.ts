import {
  datasetHref,
  projectScreenHref,
  reportsHref,
  routes,
  runHref,
  validationHref,
} from "@/navigation/routes";
import { services } from "@/services";
import { SEVERITIES } from "@/types";

/** Records of the sample data that the walkthrough follows. */
const PROJECT = "prj-wheat-nitrogen";
const METHODOLOGY = "doc-wheat-pot-plan";
const DATASET = "ds-wheat-pot";
const VERSION = 1;

const FINDING_REVIEW = `[data-tour="finding-review"]`;

export interface StepProgress {
  status: "todo" | "working" | "done";
  /** The latest completed run of the dataset, once there is one. */
  runId?: string;
  /** Used in place of the step's own text or target when the records allow a more exact one. */
  text?: string;
  target?: string;
}

export interface WalkthroughStep {
  title: string;
  text: { todo: string; working?: string; done?: string };
  /** The existing screen where the step takes place. */
  href: (runId?: string) => string;
  /** Selects what to outline on that screen. */
  target: string;
  /** The steps after this one need its result. */
  required?: boolean;
  /**
   * Reads the visitor's own progress through the same services as the screens. A step without it
   * only introduces its screen: there is nothing to complete before moving on.
   */
  load?: () => Promise<StepProgress>;
}

async function findRun() {
  const runs = (await services.validation.listRuns(PROJECT)).filter(
    ({ dataset }) => dataset.datasetId === DATASET && dataset.version === VERSION,
  );
  return {
    runId: runs.find((run) => run.status === "completed")?.id,
    running: runs.some((run) => run.status === "queued" || run.status === "running"),
  };
}

export const walkthroughSteps: WalkthroughStep[] = [
  {
    title: "Explore the Dashboard",
    text: {
      todo: "Your research projects, validation runs and recent activity come together here. Open a project from its card, or choose View all projects. Next, we open Winter Wheat Nitrogen Response.",
    },
    href: () => routes.dashboard,
    target: `[aria-labelledby="recent-projects"]`,
  },
  {
    title: "Verify the methodology",
    text: {
      todo: "Open pot-study-sampling-plan.docx. Confirm each requirement listed in it, then choose Verify methodology.",
      working: "The document is being processed.",
      done: "The plan is verified. Only the requirements you confirmed become validation rules.",
    },
    href: () => projectScreenHref(PROJECT, "brain"),
    target: `[data-tour="document-${METHODOLOGY}"], [data-tour="requirements"]`,
    async load() {
      const document = await services.documents.get(PROJECT, METHODOLOGY);
      if (document.verified) return { status: "done" };
      return { status: document.status === "processing" ? "working" : "todo" };
    },
  },
  {
    title: "Upload the dataset",
    text: {
      todo: "Add research data here: drag in files, browse for them, or choose a folder. The sample dataset, Pot Biomass Harvest, is already uploaded, so you can go straight on.",
    },
    href: () => projectScreenHref(PROJECT, "uploads"),
    target: `[aria-labelledby="upload-method"]`,
  },
  {
    title: "Map the columns",
    text: {
      todo: "Under Column mapping, confirm the exact matches. TruSample suggests a variable for each column, and you decide.",
      working: "The dataset is being processed.",
      done: "The columns are linked to the plan. Optional: choose Prepare Research Set, so explanations can cite the project's papers.",
    },
    href: () => datasetHref(PROJECT, DATASET, VERSION),
    target: `[aria-labelledby="column-mapping"]`,
    async load() {
      const { methodology, mappings } = await services.validation.getSetup({
        projectId: PROJECT,
        datasetId: DATASET,
        version: VERSION,
        methodologyId: METHODOLOGY,
      });
      if (!methodology) {
        return {
          status: "todo",
          text: "Columns are mapped to a verified methodology. Go back to Verify the methodology first.",
        };
      }
      const undecided = mappings.some(
        (item) => item.status === "suggested" || item.status === "needs_review",
      );
      const mapped = mappings.some((item) => item.status === "confirmed");
      return { status: mapped && !undecided ? "done" : "todo" };
    },
  },
  {
    title: "Validate the dataset",
    text: {
      todo: "Choose Run Validation. In this demo, findings prepared for the sample dataset are replayed.",
      working: "The checks are running. This takes a few seconds.",
      done: "The run is finished and stays in the project's history.",
    },
    href: () => validationHref(PROJECT, DATASET, VERSION),
    target: `[data-tour="run-validation"]`,
    required: true,
    async load() {
      const { runId, running } = await findRun();
      if (running) return { status: "working", runId };
      return { status: runId ? "done" : "todo", runId };
    },
  },
  {
    title: "Review the findings",
    text: {
      todo: "Open a finding, look at its affected rows, then choose a review status.",
      done: "Your review is saved beside the finding. The finding and the data stay as they are.",
    },
    href: (runId) =>
      runId ? runHref(PROJECT, "results", runId) : projectScreenHref(PROJECT, "results"),
    target: FINDING_REVIEW,
    async load() {
      const { runId } = await findRun();
      if (!runId) return { status: "todo" };
      const { findings } = await services.validation.getResults(PROJECT, runId);
      const [first] = SEVERITIES.flatMap((severity) =>
        findings.filter((finding) => finding.severity === severity),
      );
      if (!first) {
        return { status: "done", runId, text: "The checks found nothing to report in this run." };
      }
      if (findings.some((finding) => finding.reviewStatus !== "not_reviewed")) {
        return { status: "done", runId };
      }
      return {
        status: "todo",
        runId,
        text: `Open "${first.title}", look at the affected rows, then choose a review status.`,
        target: `[data-tour="finding-${first.id}"], ${FINDING_REVIEW}`,
      };
    },
  },
  {
    title: "Generate explanations",
    text: {
      todo: "Choose Generate Explanations. In this demo the text is prewritten, so nothing is sent to an AI.",
      working: "The explanations are being prepared.",
      done: "Explanations are kept apart from the findings, so AI text never changes a result.",
    },
    href: (runId) =>
      runId ? runHref(PROJECT, "explanations", runId) : projectScreenHref(PROJECT, "explanations"),
    target: `[data-tour="generate-explanations"]`,
    async load() {
      const { runId } = await findRun();
      if (!runId) return { status: "todo" };
      const { explanations } = await services.explanations.get(PROJECT, runId);
      if (explanations.length === 0) {
        return {
          status: "done",
          runId,
          text: "This run has no findings, so there is nothing to explain.",
        };
      }
      if (explanations.some((item) => item.status === "generating")) {
        return { status: "working", runId };
      }
      const explained = explanations.some((item) => item.versions.length > 0);
      return { status: explained ? "done" : "todo", runId };
    },
  },
  {
    title: "Create the PDF report",
    text: {
      todo: "Choose Generate Report and pick a type. The Combined report holds the findings, your review and the explanations.",
      working: "The PDF is being written.",
      done: "Your PDF is ready. Choose Download Report to save it.",
    },
    href: (runId) => reportsHref(PROJECT, runId),
    target: `[data-tour="generate-report"]`,
    async load() {
      const { runId } = await findRun();
      const reports = (await services.reports.list(PROJECT)).filter(
        (report) => report.runId === runId,
      );
      if (reports.some((report) => report.status === "generating")) {
        return { status: "working", runId };
      }
      const ready = reports.some((report) => report.status === "ready");
      return { status: ready ? "done" : "todo", runId };
    },
  },
];
