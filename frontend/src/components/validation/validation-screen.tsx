"use client";

import { ArrowRight, Database, Play, ShieldCheck, TriangleAlert } from "lucide-react";
import Link from "next/link";
import { useRef, useState } from "react";
import { useCurrentProject } from "@/components/layout/project-context";
import { Button, ButtonLink } from "@/components/shared/button";
import { Card, Section } from "@/components/shared/card";
import { Field, Select } from "@/components/shared/form";
import { PageHeader } from "@/components/shared/page-header";
import { RadioCards } from "@/components/shared/radio-cards";
import {
  EmptyState,
  ErrorState,
  InlineError,
  LoadingRegion,
  Skeleton,
  StaleNotice,
} from "@/components/shared/states";
import { usePolling } from "@/hooks/use-polling";
import { useQueryParams } from "@/hooks/use-query-params";
import { useResource } from "@/hooks/use-resource";
import { useSubmission } from "@/hooks/use-submission";
import { datasetHref, documentHref, projectScreenHref, routes } from "@/navigation/routes";
import { services } from "@/services";
import {
  type DatasetVersionSummary,
  typeIncludes,
  VALIDATION_ENGINES,
  VALIDATION_TYPES,
  type ValidationCheck,
  type ValidationRunDetails,
  type ValidationRunSummary,
  type ValidationSetup,
  type ValidationType,
} from "@/types";
import { formatDateTime } from "@/utils/format";
import { validationTypeLabels } from "@/utils/labels";
import { availableChecks, EngineSettings } from "./check-settings";
import { ExecutionPanel } from "./execution-panel";
import { RunTable } from "./run-table";

const isActive = (run?: Pick<ValidationRunSummary, "status">) =>
  run?.status === "queued" || run?.status === "running";

export function ValidationScreen({ projectId }: { projectId: string }) {
  const { project } = useCurrentProject();
  const versions = useResource(`datasets:${projectId}`, () => services.datasets.list(projectId));
  const runs = useResource(`runs:${projectId}`, () => services.validation.listRuns(projectId));
  usePolling(runs.data?.some(isActive) ?? false, runs.reload);

  const error = versions.error ?? runs.error;
  return (
    <>
      <PageHeader
        context={project.data?.name}
        title="Validation"
        description="Choose what to check, then run it. Every run is saved with the exact dataset and methodology versions it used."
      />
      {error && (
        <ErrorState
          error={error}
          onRetry={() => {
            versions.reload();
            runs.reload();
          }}
          action={<ButtonLink href={routes.projects}>View All Projects</ButtonLink>}
        />
      )}
      {!error && (!versions.data || !runs.data) && <ValidationSkeleton />}
      {!error && versions.data?.length === 0 && (
        <EmptyState
          icon={Database}
          title="No datasets to validate"
          description="Upload a dataset first, then come back to check it."
          action={
            <ButtonLink
              variant="primary"
              href={projectScreenHref(projectId, "uploads")}
            >
              Upload Dataset
            </ButtonLink>
          }
        />
      )}
      {!error && versions.data && versions.data.length > 0 && runs.data && (
        <div className="space-y-6">
          {(versions.stale || runs.stale) && (
            <StaleNotice
              onRetry={() => {
                versions.reload();
                runs.reload();
              }}
            />
          )}
          <ValidationContent
            projectId={projectId}
            projectName={project.data?.name}
            versions={versions.data}
            runs={runs.data}
            onRunsChanged={runs.reload}
          />
        </div>
      )}
    </>
  );
}

function ValidationSkeleton() {
  return (
    <LoadingRegion label="Loading validation settings">
      <Skeleton className="h-48" />
      <div className="grid gap-6 lg:grid-cols-2">
        <Skeleton className="h-80" />
        <Skeleton className="h-80" />
      </div>
    </LoadingRegion>
  );
}

const versionValue = (item: Pick<DatasetVersionSummary, "datasetId" | "version">) =>
  `${item.datasetId}@${item.version}`;

interface ValidationContentProps {
  projectId: string;
  projectName?: string;
  versions: DatasetVersionSummary[];
  runs: ValidationRunSummary[];
  onRunsChanged: () => void;
}

function ValidationContent({
  projectId,
  projectName,
  versions,
  runs,
  onRunsChanged,
}: ValidationContentProps) {
  const [params, setParams] = useQueryParams();
  const runArea = useRef<HTMLDivElement>(null);
  const datasetId = params.get("dataset");
  const requested = Number(params.get("version"));
  const methodologyId = params.get("methodology");
  const runId = params.get("run");

  const ofDataset = versions.filter((item) => item.datasetId === datasetId);
  const selected =
    ofDataset.find((item) => item.version === requested) ??
    ofDataset.find((item) => item.isLatest) ??
    versions[0];
  const selection = {
    projectId,
    datasetId: selected.datasetId,
    version: selected.version,
    methodologyId,
  };

  const setup = useResource(
    `setup:${projectId}:${versionValue(selected)}:${methodologyId ?? ""}`,
    () => services.validation.getSetup(selection),
  );
  usePolling(setup.data?.dataset.status === "processing", setup.reload);
  const run = useResource(runId && `run:${projectId}:${runId}`, () =>
    services.validation.getRun(projectId, runId ?? ""),
  );
  usePolling(isActive(run.data), run.reload);

  const datasetRuns = runs.filter((item) => item.dataset.datasetId === selected.datasetId);
  const finished = datasetRuns.filter((item) => !isActive(item));
  // Runs started elsewhere, such as in another tab. The open run has its own panel.
  const inProgress = datasetRuns.filter((item) => isActive(item) && item.id !== runId);

  function showRun(started: ValidationRunDetails) {
    setParams({
      dataset: started.dataset.datasetId,
      version: String(started.dataset.version),
      run: started.id,
    });
    onRunsChanged();
    setTimeout(() => {
      runArea.current?.scrollIntoView({ block: "start" });
      runArea.current?.focus({ preventScroll: true });
    });
  }

  return (
    <>
      <div ref={runArea} tabIndex={-1} className="scroll-mt-20 outline-none empty:hidden">
        {run.status === "loading" && runId && <Skeleton className="h-72" />}
        {run.error && (
          <ErrorState
            error={run.error}
            onRetry={run.reload}
            action={<Button onClick={() => setParams({ run: null })}>Close</Button>}
          />
        )}
        {run.stale && (
          <div className="mb-3">
            <StaleNotice onRetry={run.reload} />
          </div>
        )}
        {run.data && <ExecutionPanel run={run.data} onClose={() => setParams({ run: null })} />}
      </div>

      <Section id="settings" title="Validation settings">
        <Card className="grid gap-4 p-5 md:grid-cols-2">
          <Field label="Dataset version">
            {(control) => (
              <Select
                {...control}
                value={versionValue(selected)}
                onChange={(event) => {
                  const next = versions.find((item) => versionValue(item) === event.target.value);
                  if (!next) return;
                  setParams({
                    dataset: next.datasetId,
                    version: String(next.version),
                    methodology: null,
                    run: null,
                  });
                }}
                options={versions.map((item) => ({
                  value: versionValue(item),
                  label: `${item.name} v${item.version}`,
                }))}
              />
            )}
          </Field>
          <Field label="Verified methodology version">
            {(control) => (
              <Select
                {...control}
                value={setup.data?.methodology?.documentId ?? ""}
                disabled={!setup.data?.methodology}
                onChange={(event) => setParams({ methodology: event.target.value })}
                options={
                  setup.data?.methodology
                    ? setup.data.methodologies.map((item) => ({
                        value: item.documentId,
                        label: `${item.filename} v${item.version}`,
                      }))
                    : [{ value: "", label: setup.data ? "None verified" : "Loading" }]
                }
              />
            )}
          </Field>
          <dl className="flex flex-wrap gap-x-6 gap-y-1 border-t border-line pt-4 text-[13px] md:col-span-2">
            {[
              { label: "Project", value: projectName ?? "" },
              { label: "Experiment", value: selected.experimentName },
              {
                label: "Previous validation",
                value: finished[0] ? formatDateTime(finished[0].startedAt) : "None",
              },
            ].map((item) => (
              <div key={item.label} className="flex gap-1.5">
                <dt className="text-muted">{item.label}</dt>
                <dd className="font-semibold">{item.value}</dd>
              </div>
            ))}
          </dl>
        </Card>
      </Section>

      {setup.error && <ErrorState error={setup.error} onRetry={setup.reload} />}
      {setup.status === "loading" && <ValidationSkeleton />}
      {setup.data && (
        <RunSettings
          // A different dataset or methodology starts with every check on again.
          key={`${versionValue(selected)}:${setup.data.methodology?.documentId ?? ""}`}
          projectId={projectId}
          setup={setup.data}
          busy={datasetRuns.some(
            (item) => isActive(item) && item.dataset.version === selected.version,
          )}
          onStarted={showRun}
        />
      )}

      {inProgress.length > 0 && (
        <Section id="runs-in-progress" title="In progress">
          <RunTable caption="Validation runs in progress" runs={inProgress} />
        </Section>
      )}
      <Section id="previous-runs" title="Previous runs of this dataset">
        {finished.length === 0 ? (
          <EmptyState
            icon={ShieldCheck}
            title="No finished runs yet"
            description="Finished runs of every version are listed here and never replaced."
          />
        ) : (
          <RunTable caption="Previous validation runs" runs={finished} />
        )}
      </Section>
    </>
  );
}

const typeDescriptions: Record<ValidationType, string> = {
  both: "Data quality and methodology",
  general: "Data quality on its own",
  methodology: "Against your methodology",
};

interface RunSettingsProps {
  projectId: string;
  setup: ValidationSetup;
  /** True while this version is already being validated. */
  busy: boolean;
  onStarted: (run: ValidationRunDetails) => void;
}

function RunSettings({ projectId, setup, busy, onStarted }: RunSettingsProps) {
  const [chosenType, setChosenType] = useState<ValidationType>("both");
  const [turnedOff, setTurnedOff] = useState<ReadonlySet<ValidationCheck>>(new Set());
  const { submit, saving, failure } = useSubmission();

  const canRun = (type: ValidationType) =>
    VALIDATION_ENGINES.every((engine) => !typeIncludes(type, engine) || !setup.blocked[engine]);
  const type = canRun(chosenType)
    ? chosenType
    : (VALIDATION_TYPES.find((item) => canRun(item)) ?? chosenType);

  const checks = VALIDATION_ENGINES.filter((engine) => typeIncludes(type, engine))
    .flatMap((engine) => [...availableChecks(setup, engine)])
    .filter((check) => !turnedOff.has(check));

  function toggle(check: ValidationCheck) {
    const next = new Set(turnedOff);
    if (!next.delete(check)) next.add(check);
    setTurnedOff(next);
  }

  const run = () =>
    submit(
      () =>
        services.validation.start({
          projectId,
          datasetId: setup.dataset.datasetId,
          version: setup.dataset.version,
          methodologyId: setup.methodology?.documentId ?? null,
          type,
          checks,
        }),
      onStarted,
    );

  let hint = `${checks.length} checks will run on ${setup.dataset.name} v${setup.dataset.version}.`;
  if (checks.length === 1) hint = hint.replace("checks", "check");
  if (busy) hint = "This version is being validated now.";
  else if (!canRun(type)) hint = "This dataset cannot be validated yet.";
  else if (checks.length === 0) hint = "Turn on at least one check.";

  return (
    <>
      <Section id="validation-type" title="Validation type">
        <div className="space-y-4">
          <RadioCards
            legend="Validation type"
            value={type}
            onChange={setChosenType}
            options={VALIDATION_TYPES.map((value) => ({
              value,
              label: validationTypeLabels[value],
              description: typeDescriptions[value],
              disabled: !canRun(value),
            }))}
          />
          <BlockedNotice projectId={projectId} setup={setup} />
          <div className="grid items-start gap-6 lg:grid-cols-2">
            {VALIDATION_ENGINES.map((engine) => (
              <EngineSettings
                key={engine}
                engine={engine}
                setup={setup}
                included={typeIncludes(type, engine)}
                turnedOff={turnedOff}
                onToggle={toggle}
              />
            ))}
          </div>
        </div>
      </Section>

      <ConfirmedMappings projectId={projectId} setup={setup} />

      <div className="sticky bottom-[calc(1rem+var(--walkthrough-height,0px))] z-10 space-y-3">
        {failure && <InlineError>{failure}</InlineError>}
        <div
          data-tour="run-validation"
          className="flex items-center justify-between gap-3 rounded-xl border border-brand-accent/30 bg-brand-tint px-4 py-3 shadow-md sm:px-5"
        >
          <p className="min-w-0 font-semibold break-words">{hint}</p>
          <Button
            variant="primary"
            busy={saving}
            disabled={busy || !canRun(type) || checks.length === 0}
            onClick={run}
          >
            {!saving && <Play aria-hidden className="size-4" />}
            Run Validation
          </Button>
        </div>
      </div>
    </>
  );
}

/** Says why an engine cannot run and links to the place where it can be resolved. */
function BlockedNotice({ projectId, setup }: { projectId: string; setup: ValidationSetup }) {
  const { blocked, dataset, methodology, unverifiedMethodology, mappings } = setup;
  const reason = blocked.general ?? blocked.methodology;
  if (!reason) return null;

  let action: { label: string; href: string } | null = null;
  if (!blocked.general) {
    if (!methodology) {
      action = unverifiedMethodology
        ? {
            label: `Review ${unverifiedMethodology.filename}`,
            href: documentHref(projectId, unverifiedMethodology.documentId),
          }
        : { label: "Open Project Brain", href: projectScreenHref(projectId, "brain") };
    } else if (
      mappings.some((item) => item.status === "suggested" || item.status === "needs_review") ||
      !mappings.some((item) => item.status === "confirmed")
    ) {
      action = {
        label: "Review column mapping",
        href: mappingHref(projectId, setup),
      };
    }
  } else {
    action = {
      label: "Open Dataset Overview",
      href: datasetHref(projectId, dataset.datasetId, dataset.version),
    };
  }

  return (
    <div className="flex flex-wrap items-center gap-x-4 gap-y-2 rounded-lg border border-warning-line bg-warning-soft px-4 py-3">
      <TriangleAlert aria-hidden className="size-4 shrink-0 text-warning" />
      <p className="min-w-0 flex-1 basis-60">
        {!blocked.general && (
          <span className="font-semibold">Methodology checks are unavailable. </span>
        )}
        {reason}
      </p>
      {action && (
        <ButtonLink size="sm" href={action.href}>
          {action.label}
        </ButtonLink>
      )}
    </div>
  );
}

function mappingHref(projectId: string, { dataset, methodology }: ValidationSetup) {
  const href = datasetHref(projectId, dataset.datasetId, dataset.version);
  return methodology ? `${href}&methodology=${methodology.documentId}#column-mapping` : href;
}

function ConfirmedMappings({ projectId, setup }: { projectId: string; setup: ValidationSetup }) {
  const confirmed = setup.mappings.filter((item) => item.status === "confirmed");
  const href = mappingHref(projectId, setup);
  if (!setup.methodology) return null;
  return (
    <Section
      id="confirmed-mappings"
      title="Confirmed column mappings"
      action={
        <Link href={href} className="text-[13px] font-semibold text-brand hover:underline">
          Edit in Dataset Overview
        </Link>
      }
    >
      {confirmed.length === 0 ? (
        <p className="text-muted">
          None yet. Methodology checks only use mappings you have confirmed.
        </p>
      ) : (
        <Card className="px-5 py-4">
          <ul className="grid gap-x-8 gap-y-2 md:grid-cols-2">
            {confirmed.map((item) => (
              <li key={item.column} className="flex flex-wrap items-center gap-x-2">
                <span className="break-all">{item.column}</span>
                <ArrowRight aria-hidden className="size-3.5 text-muted" />
                <span className="sr-only">is</span>
                <span className="font-semibold">{item.variable}</span>
              </li>
            ))}
          </ul>
        </Card>
      )}
    </Section>
  );
}
