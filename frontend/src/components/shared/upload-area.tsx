"use client";

import { FileUp } from "lucide-react";
import { type DragEvent, type Ref, useEffect, useId, useRef, useState } from "react";
import { cn } from "@/utils/cn";
import {
  checkFiles,
  MAX_FILE_MB,
  type RejectedFile,
  uploadFormats,
  type UploadKind,
} from "@/utils/files";
import { Button } from "./button";
import { InlineError } from "./states";

interface FileInputProps {
  ref: Ref<HTMLInputElement>;
  label: string;
  kind: UploadKind;
  multiple?: boolean;
  folder?: boolean;
  onFiles: (files: File[]) => void;
}

/** Hidden picker. Open it from a real button with `ref.current?.click()`. */
export function FileInput({ ref, label, kind, multiple, folder, onFiles }: FileInputProps) {
  return (
    <input
      ref={ref}
      type="file"
      aria-label={label}
      tabIndex={-1}
      className="hidden"
      multiple={multiple || folder}
      webkitdirectory={folder ? "" : undefined}
      accept={folder ? undefined : uploadFormats[kind].map((format) => `.${format}`).join(",")}
      onChange={(event) => {
        const files = [...(event.target.files ?? [])];
        // Clearing lets the same file be chosen again.
        event.target.value = "";
        if (files.length > 0) onFiles(files);
      }}
    />
  );
}

/** Dropping beside the target would make the browser leave the page and lose the queue. */
function useIgnoreStrayDrops() {
  useEffect(() => {
    const ignore = (event: Event) => event.preventDefault();
    window.addEventListener("dragover", ignore);
    window.addEventListener("drop", ignore);
    return () => {
      window.removeEventListener("dragover", ignore);
      window.removeEventListener("drop", ignore);
    };
  }, []);
}

interface UploadAreaProps {
  /** Names the area for screen readers, such as "Upload methodology documents". */
  label: string;
  kind: UploadKind;
  hint?: string;
  folder?: boolean;
  onFiles: (files: File[]) => void;
}

export function UploadArea({ label, kind, hint, folder, onFiles }: UploadAreaProps) {
  const input = useRef<HTMLInputElement>(null);
  const hintId = useId();
  const [dragging, setDragging] = useState(false);
  const [rejected, setRejected] = useState<RejectedFile[]>([]);
  useIgnoreStrayDrops();

  function receive(files: File[]) {
    const result = checkFiles(files, kind);
    setRejected(result.rejected);
    if (result.accepted.length > 0) onFiles(result.accepted);
  }

  function handleDrop(event: DragEvent) {
    event.preventDefault();
    setDragging(false);
    receive([...event.dataTransfer.files]);
  }

  const formats = uploadFormats[kind].map((format) => format.toUpperCase()).join(", ");

  return (
    <div role="group" aria-label={label} className="space-y-3">
      <div
        onDragOver={(event) => {
          event.preventDefault();
          setDragging(true);
        }}
        onDragLeave={(event) => {
          if (!event.currentTarget.contains(event.relatedTarget as Node | null)) setDragging(false);
        }}
        onDrop={handleDrop}
        className={cn(
          "flex flex-col items-center rounded-xl border border-dashed px-5 py-7 text-center transition-colors",
          dragging ? "border-brand-accent bg-brand-soft" : "border-gray-300 bg-brand-tint/50",
        )}
      >
        <FileUp aria-hidden className="size-6 text-brand-accent" strokeWidth={1.75} />
        <p className="mt-2 font-semibold">
          {folder ? "Choose a folder to add its files" : "Drag files here"}
        </p>
        <p id={hintId} className="mt-0.5 text-[13px] text-muted">
          {formats}, up to {MAX_FILE_MB} MB each.{hint && ` ${hint}`}
          <span className="mt-1 block">
            Leave out names, patient identifiers and other personal information.
          </span>
        </p>
        <Button
          size="sm"
          className="mt-3"
          aria-describedby={hintId}
          onClick={() => input.current?.click()}
        >
          {folder ? "Browse Folders" : "Browse Files"}
        </Button>
        <FileInput
          ref={input}
          label={label}
          kind={kind}
          multiple
          folder={folder}
          onFiles={receive}
        />
      </div>
      <RejectedFiles files={rejected} />
    </div>
  );
}

const LISTED_REJECTIONS = 4;

export function RejectedFiles({ files }: { files: RejectedFile[] }) {
  if (files.length === 0) return null;
  const hidden = files.length - LISTED_REJECTIONS;
  return (
    <InlineError>
      <span className="min-w-0">
        <span className="font-semibold">
          {files.length === 1 ? "1 file was not added." : `${files.length} files were not added.`}
        </span>
        {files.slice(0, LISTED_REJECTIONS).map((file, index) => (
          <span key={`${file.filename}-${index}`} className="block break-words">
            {file.filename}: {file.reason}
          </span>
        ))}
        {hidden > 0 && <span className="block">And {hidden} more.</span>}
      </span>
    </InlineError>
  );
}
