"use client";

import { Cloud, FileSpreadsheet, FolderOpen, type LucideIcon } from "lucide-react";
import { useState } from "react";
import { StatusBadge } from "@/components/shared/badge";
import { Card, Section } from "@/components/shared/card";
import { UploadArea } from "@/components/shared/upload-area";
import { cn } from "@/utils/cn";

export const DATASET_EXTENSIONS = ["csv", "xlsx"];

type Method = "local" | "folder" | "cloud";

const methods: { value: Method; label: string; description: string; icon: LucideIcon }[] = [
  {
    value: "local",
    label: "Local Upload",
    description: "Choose or drag files",
    icon: FileSpreadsheet,
  },
  {
    value: "folder",
    label: "Folder Upload",
    description: "Add every dataset in a folder",
    icon: FolderOpen,
  },
  {
    value: "cloud",
    label: "Cloud Storage",
    description: "Google Drive or OneDrive",
    icon: Cloud,
  },
];

export function UploadMethods({ onFiles }: { onFiles: (files: File[]) => void }) {
  const [method, setMethod] = useState<Method>("local");
  return (
    <Section id="upload-method" title="Choose how to upload">
      <fieldset className="grid gap-3 sm:grid-cols-3">
        <legend className="sr-only">Upload method</legend>
        {methods.map(({ value, label, description, icon: Icon }) => (
          <label
            key={value}
            className={cn(
              "flex cursor-pointer items-center gap-3 rounded-xl border px-4 py-3 shadow-xs transition-colors",
              "has-focus-visible:outline-2 has-focus-visible:outline-offset-2 has-focus-visible:outline-brand-accent",
              method === value
                ? "border-brand-accent bg-brand-tint"
                : "border-line bg-white hover:border-gray-300",
            )}
          >
            <input
              type="radio"
              name="upload-method"
              value={value}
              checked={method === value}
              onChange={() => setMethod(value)}
              className="sr-only"
            />
            <Icon
              aria-hidden
              className={cn("size-5 shrink-0", method === value ? "text-brand" : "text-muted")}
              strokeWidth={1.75}
            />
            <span>
              <span className="block font-bold">{label}</span>
              <span className="block text-[13px] text-muted">{description}</span>
            </span>
          </label>
        ))}
      </fieldset>
      <div className="mt-3">
        {method === "cloud" ? (
          <CloudStorage />
        ) : (
          <UploadArea
            key={method}
            label={method === "folder" ? "Upload a folder of datasets" : "Upload datasets"}
            extensions={DATASET_EXTENSIONS}
            hint="A workbook is registered as one dataset."
            folder={method === "folder"}
            onFiles={onFiles}
          />
        )}
      </div>
    </Section>
  );
}

const providers = ["Google Drive", "OneDrive"];

/** Entry point only. Connecting needs sign-in and backend support that do not exist yet. */
function CloudStorage() {
  return (
    <Card>
      <ul className="divide-y divide-line">
        {providers.map((provider) => (
          <li key={provider} className="flex items-center justify-between gap-4 px-5 py-4">
            <span className="font-bold">{provider}</span>
            <StatusBadge tone="neutral">Not connected</StatusBadge>
          </li>
        ))}
      </ul>
      <p className="border-t border-line bg-subtle px-5 py-3 text-muted">
        Cloud import is not available yet. Download the file from your cloud storage, then add it
        with Local Upload.
      </p>
    </Card>
  );
}
