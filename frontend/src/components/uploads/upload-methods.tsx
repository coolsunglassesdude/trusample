"use client";

import { Cloud, FileSpreadsheet, FolderOpen } from "lucide-react";
import { useState } from "react";
import { StatusBadge } from "@/components/shared/badge";
import { Card, Section } from "@/components/shared/card";
import { RadioCards, type RadioCardOption } from "@/components/shared/radio-cards";
import { UploadArea } from "@/components/shared/upload-area";

export const DATASET_EXTENSIONS = ["csv", "xlsx"];

type Method = "local" | "folder" | "cloud";

const methods: RadioCardOption<Method>[] = [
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
      <RadioCards
        legend="Upload method"
        options={methods}
        value={method}
        onChange={setMethod}
      />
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
