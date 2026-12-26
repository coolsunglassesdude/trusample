import { type LucideIcon, Upload } from "lucide-react";
import Link from "next/link";
import { StatusBadge } from "@/components/shared/badge";
import { Button, ButtonLink } from "@/components/shared/button";
import { Card } from "@/components/shared/card";
import { datasetHref, type ProjectScreen, projectScreenHref } from "@/navigation/routes";
import type { ProjectBrainSummary, RecentUpload } from "@/types";
import { formatRelative } from "@/utils/format";
import { brainStatusLabels } from "@/utils/labels";

function ScreenButton({
  projectId,
  screen,
  label,
  icon: Icon,
}: {
  projectId: string;
  screen: ProjectScreen;
  label: string;
  icon: LucideIcon;
}) {
  const href = projectScreenHref(projectId, screen);
  const content = (
    <>
      <Icon aria-hidden className="size-4" />
      {label}
    </>
  );
  if (href) {
    return (
      <ButtonLink href={href} className="w-full">
        {content}
      </ButtonLink>
    );
  }
  return (
    <>
      <Button disabled className="w-full">
        {content}
      </Button>
      <p className="mt-2 text-center text-xs text-muted">This screen is not built yet.</p>
    </>
  );
}

export function ProjectBrainCard({
  projectId,
  brain,
}: {
  projectId: string;
  brain: ProjectBrainSummary;
}) {
  const status = brainStatusLabels[brain.status];
  const rows = [
    { label: "Uploaded documents", value: brain.totalDocuments },
    { label: "Methodology", value: brain.methodologyDocuments },
    { label: "Research context", value: brain.contextDocuments },
  ];
  return (
    <Card className="p-5">
      <div className="flex items-center justify-between gap-3">
        <h2 className="text-base font-bold">Project Brain</h2>
        <StatusBadge tone={status.tone}>{status.label}</StatusBadge>
      </div>
      <p className="mt-1 text-muted">Methodology and context used by validation and explanations.</p>
      <dl className="my-4 space-y-1.5">
        {rows.map((row) => (
          <div key={row.label} className="flex justify-between gap-4">
            <dt className="text-muted">{row.label}</dt>
            <dd className="font-semibold tabular-nums">{row.value}</dd>
          </div>
        ))}
      </dl>
      <ScreenButton
        projectId={projectId}
        screen="brain"
        label="Upload Documents"
        icon={Upload}
      />
    </Card>
  );
}

function UploadLink({ projectId, upload }: { projectId: string; upload: RecentUpload }) {
  const href = datasetHref(projectId, upload.datasetId, upload.version);
  const name = (
    <>
      {upload.name} <span className="font-normal text-muted">v{upload.version}</span>
    </>
  );
  if (!href) return <span className="min-w-0 truncate">{name}</span>;
  return (
    <Link
      href={href}
      title={upload.filename}
      className="min-w-0 truncate font-semibold hover:text-brand hover:underline"
    >
      {name}
    </Link>
  );
}

export function DataUploadCard({
  projectId,
  datasetCount,
  uploads,
}: {
  projectId: string;
  datasetCount: number;
  uploads: RecentUpload[];
}) {
  return (
    <Card className="p-5">
      <h2 className="text-base font-bold">Data Upload</h2>
      <dl className="mt-1 flex justify-between gap-4">
        <dt className="text-muted">Registered datasets</dt>
        <dd className="font-semibold tabular-nums">{datasetCount}</dd>
      </dl>
      <h3 className="mt-4 mb-2 text-[13px] font-semibold">Recent uploads</h3>
      {uploads.length === 0 ? (
        <p className="mb-4 text-muted">No datasets uploaded yet.</p>
      ) : (
        <ul className="mb-4 space-y-2.5">
          {uploads.map((upload) => (
            <li
              key={`${upload.datasetId}-${upload.version}`}
              className="flex items-baseline justify-between gap-3"
            >
              <UploadLink projectId={projectId} upload={upload} />
              <span className="shrink-0 text-xs text-muted">
                {formatRelative(upload.uploadedAt)}
              </span>
            </li>
          ))}
        </ul>
      )}
      <ScreenButton projectId={projectId} screen="uploads" label="Upload Datasets" icon={Upload} />
    </Card>
  );
}
