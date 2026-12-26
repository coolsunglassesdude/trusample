"use client";

import { FlaskConical, Upload } from "lucide-react";
import { useRef, useState } from "react";
import { useCurrentProject } from "@/components/layout/project-context";
import { AddExperimentButton } from "@/components/projects/add-experiment-button";
import { Button, ButtonLink } from "@/components/shared/button";
import { Section } from "@/components/shared/card";
import { PageHeader } from "@/components/shared/page-header";
import {
  EmptyState,
  ErrorState,
  LoadingRegion,
  Skeleton,
  StaleNotice,
} from "@/components/shared/states";
import { FileInput, RejectedFiles } from "@/components/shared/upload-area";
import { UploadQueue } from "@/components/shared/upload-queue";
import { usePolling } from "@/hooks/use-polling";
import { useResource } from "@/hooks/use-resource";
import { useUploadQueue } from "@/hooks/use-upload-queue";
import { routes } from "@/navigation/routes";
import { type DatasetTarget, services } from "@/services";
import type { DatasetVersionRef, DatasetVersionSummary, Experiment } from "@/types";
import { checkFiles, type RejectedFile } from "@/utils/files";
import { pluralize } from "@/utils/format";
import { datasetStatusLabels } from "@/utils/labels";
import { DatasetTable } from "./dataset-table";
import { NEW_DATASET, type StagedDataset, StagedFiles, stageFile } from "./staged-files";
import { DATASET_EXTENSIONS, UploadMethods } from "./upload-methods";

export function UploadsScreen({ projectId }: { projectId: string }) {
  const { project } = useCurrentProject();
  const versions = useResource(`datasets:${projectId}`, () => services.datasets.list(projectId));
  const experiments = useResource(`experiments:${projectId}`, () =>
    services.projects.listExperiments(projectId),
  );
  const processing = versions.data?.some((version) => version.status === "processing");
  usePolling(processing ?? false, versions.reload);

  const error = versions.error ?? experiments.error;
  if (!error && versions.data && experiments.data) {
    return (
      <UploadsContent
        projectId={projectId}
        projectName={project.data?.name}
        versions={versions.data}
        stale={versions.stale}
        experiments={experiments.data}
        onChanged={versions.reload}
        onExperimentAdded={experiments.reload}
      />
    );
  }
  return (
    <>
      <PageHeader context={project.data?.name} title="Data Upload" />
      {error ? (
        <ErrorState
          error={error}
          onRetry={() => {
            versions.reload();
            experiments.reload();
          }}
          action={<ButtonLink href={routes.projects}>View All Projects</ButtonLink>}
        />
      ) : (
        <LoadingRegion label="Loading datasets">
          <Skeleton className="h-72" />
          <Skeleton className="h-64" />
        </LoadingRegion>
      )}
    </>
  );
}

interface UploadsContentProps {
  projectId: string;
  projectName?: string;
  versions: DatasetVersionSummary[];
  stale: boolean;
  experiments: Experiment[];
  onChanged: () => void;
  onExperimentAdded: () => void;
}

function UploadsContent({
  projectId,
  projectName,
  versions,
  stale,
  experiments,
  onChanged,
  onExperimentAdded,
}: UploadsContentProps) {
  const [staged, setStaged] = useState<StagedDataset[]>([]);
  const [rejected, setRejected] = useState<RejectedFile[]>([]);
  const stagedArea = useRef<HTMLDivElement>(null);
  const datasetPicker = useRef<HTMLInputElement>(null);
  const versionPicker = useRef<HTMLInputElement>(null);
  const versionTarget = useRef(NEW_DATASET);
  const queue = useUploadQueue<DatasetTarget, DatasetVersionRef>({
    upload: (file, target, onProgress) =>
      services.datasets.register({ projectId, target, file }, onProgress),
    onUploaded: onChanged,
  });

  const latest = versions.filter((version) => version.isLatest);
  const hasExperiments = experiments.length > 0;

  function addFiles(files: File[], target = NEW_DATASET) {
    const result = checkFiles(files, DATASET_EXTENSIONS);
    setRejected(result.rejected);
    if (result.accepted.length === 0) return;
    // With one experiment there is nothing to choose.
    const experimentId = experiments.length === 1 ? experiments[0].id : "";
    setStaged((current) => [
      ...current,
      ...result.accepted.map((file) => stageFile(file, target, experimentId)),
    ]);
    // The picker can be opened from the table, far below the form it fills in.
    setTimeout(() => {
      stagedArea.current?.scrollIntoView({ block: "start" });
      stagedArea.current?.focus({ preventScroll: true });
    });
  }

  function startUploads(entries: { file: File; input: DatasetTarget }[]) {
    queue.add(entries);
    setStaged([]);
  }

  const rows = queue.items.map((item) => {
    const { result } = item;
    const registered =
      result &&
      versions.find(
        (version) => version.datasetId === result.datasetId && version.version === result.version,
      );
    return {
      ...item,
      label: registered && datasetStatusLabels[registered.status],
      note: result && `registered as ${result.name} v${result.version}`,
    };
  });
  const finished = queue.items.filter((item) => item.status === "uploaded");

  return (
    <>
      <PageHeader
        context={projectName}
        title="Data Upload"
        description={`${pluralize(latest.length, "registered dataset")}. Original files are kept exactly as you upload them.`}
        actions={
          hasExperiments && (
            <Button variant="primary" onClick={() => datasetPicker.current?.click()}>
              <Upload aria-hidden className="size-4" />
              Upload Dataset
            </Button>
          )
        }
      />
      <FileInput
        ref={datasetPicker}
        label="Choose dataset files"
        extensions={DATASET_EXTENSIONS}
        multiple
        onFiles={(files) => addFiles(files)}
      />
      <FileInput
        ref={versionPicker}
        label="Choose a file for the new version"
        extensions={DATASET_EXTENSIONS}
        onFiles={(files) => addFiles(files, versionTarget.current)}
      />

      <div className="space-y-8">
        {stale && <StaleNotice onRetry={onChanged} />}
        {hasExperiments ? (
          <UploadMethods onFiles={(files) => addFiles(files)} />
        ) : (
          <EmptyState
            icon={FlaskConical}
            title="Add an experiment first"
            description="Every dataset belongs to an experiment, so its methodology can be checked."
            action={<AddExperimentButton projectId={projectId} onAdded={onExperimentAdded} />}
          />
        )}

        <div
          ref={stagedArea}
          tabIndex={-1}
          className="scroll-mt-20 space-y-4 outline-none empty:hidden"
        >
          {rejected.length > 0 && <RejectedFiles files={rejected} />}
          {staged.length > 0 && (
            <StagedFiles
              staged={staged}
              datasets={latest}
              experiments={experiments}
              onChange={setStaged}
              onUpload={startUploads}
            />
          )}
        </div>

        {rows.length > 0 && (
          <Section
            id="upload-queue"
            title="Upload queue"
            action={
              finished.length > 0 && (
                <Button
                  size="sm"
                  variant="ghost"
                  onClick={() => finished.forEach((item) => queue.remove(item.id))}
                >
                  Clear finished
                </Button>
              )
            }
          >
            <UploadQueue
              label="Dataset uploads"
              rows={rows}
              onRetry={queue.retry}
              onRemove={queue.remove}
            />
          </Section>
        )}

        <DatasetTable
          projectId={projectId}
          versions={versions}
          experiments={experiments}
          onUploadVersion={(datasetId) => {
            versionTarget.current = datasetId;
            versionPicker.current?.click();
          }}
        />
      </div>
    </>
  );
}
