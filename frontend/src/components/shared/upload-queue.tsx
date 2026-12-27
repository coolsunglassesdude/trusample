import { RotateCw, X } from "lucide-react";
import type { UploadStatus } from "@/hooks/use-upload-queue";
import { formatBytes } from "@/utils/format";
import type { Label } from "@/utils/labels";
import { StatusBadge } from "./badge";
import { Button, IconButton } from "./button";
import { ProgressBar } from "./progress-bar";

export const uploadStatusLabels: Record<UploadStatus, Label> = {
  waiting: { label: "Waiting", tone: "neutral" },
  uploading: { label: "Uploading", tone: "blue" },
  uploaded: { label: "Uploaded", tone: "green" },
  failed: { label: "Upload failed", tone: "red" },
};

export interface UploadQueueRow {
  id: string;
  file: File;
  status: UploadStatus;
  progress: number;
  error?: string;
  /** Replaces the upload status once the backend reports what happened next. */
  label?: Label;
  /** What the file was registered as. */
  note?: string;
}

interface UploadQueueProps {
  label: string;
  rows: UploadQueueRow[];
  onRetry: (id: string) => void;
  onRemove: (id: string) => void;
}

export function UploadQueue({ label, rows, onRetry, onRemove }: UploadQueueProps) {
  if (rows.length === 0) return null;
  return (
    <ul aria-label={label} className="divide-y divide-line rounded-lg border border-line">
      {rows.map((row) => {
        const status = row.label ?? uploadStatusLabels[row.status];
        const failed = row.status === "failed";
        return (
          <li key={row.id} className="space-y-2 px-4 py-3">
            <div className="flex items-center gap-3">
              <div className="min-w-0 flex-1">
                <p className="truncate font-semibold" title={row.file.name}>
                  {row.file.name}
                </p>
                <p className="truncate text-[13px] text-muted">
                  {formatBytes(row.file.size)}
                  {row.note && `, ${row.note}`}
                </p>
              </div>
              <StatusBadge tone={status.tone}>{status.label}</StatusBadge>
              {failed && (
                <Button size="sm" onClick={() => onRetry(row.id)}>
                  <RotateCw aria-hidden className="size-3.5" />
                  Retry
                </Button>
              )}
              {row.status !== "uploading" && (
                <IconButton
                  label={`Remove ${row.file.name} from the list`}
                  onClick={() => onRemove(row.id)}
                  className="-mr-2"
                >
                  <X aria-hidden className="size-4" />
                </IconButton>
              )}
            </div>
            {(row.status === "uploading" || failed) && (
              <ProgressBar
                label={`${row.file.name} upload progress`}
                value={row.progress}
                failed={failed}
              />
            )}
            {row.error && (
              <p role="alert" className="text-[13px] text-error">
                {row.error}
              </p>
            )}
          </li>
        );
      })}
    </ul>
  );
}
