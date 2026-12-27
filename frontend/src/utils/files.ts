import { DATASET_FORMATS, DOCUMENT_FORMATS, type DocumentCategory } from "@/types";

/** The size limit of every upload. A file of exactly this size is accepted. */
export const MAX_FILE_MB = 50;
export const MAX_FILE_BYTES = MAX_FILE_MB * 1024 * 1024;

export type UploadKind = "dataset" | DocumentCategory;

/** The accepted extensions of each kind of upload. Nothing else in the app lists them. */
export const uploadFormats: Record<UploadKind, readonly string[]> = {
  dataset: DATASET_FORMATS,
  ...DOCUMENT_FORMATS,
};

export interface RejectedFile {
  filename: string;
  reason: string;
}

export function fileExtension(filename: string): string {
  const dot = filename.lastIndexOf(".");
  return dot > 0 ? filename.slice(dot + 1).toLowerCase() : "";
}

/**
 * Why a file cannot be uploaded, or null when it can. The upload controls and the simulated
 * services both call this, so they cannot disagree. A real backend must check again.
 */
export function findFileProblem(file: File, kind: UploadKind): string | null {
  const formats = uploadFormats[kind];
  if (!formats.includes(fileExtension(file.name))) {
    const names = formats.map((format) => format.toUpperCase());
    return `This file type is not supported. Use ${names.slice(0, -1).join(", ")} or ${names.at(-1)}.`;
  }
  if (file.size === 0) return "The file is empty.";
  if (file.size > MAX_FILE_BYTES) return `The file is larger than the ${MAX_FILE_MB} MB limit.`;
  return null;
}

/** Sorts chosen files into those that can be uploaded and those that cannot, with a reason. */
export function checkFiles(files: File[], kind: UploadKind) {
  const accepted: File[] = [];
  const rejected: RejectedFile[] = [];
  for (const file of files) {
    const reason = findFileProblem(file, kind);
    if (reason) rejected.push({ filename: file.name, reason });
    else accepted.push(file);
  }
  return { accepted, rejected };
}

export function saveFile(filename: string, content: Blob): void {
  const url = URL.createObjectURL(content);
  const link = document.createElement("a");
  link.href = url;
  link.download = filename;
  link.click();
  // Revoking at once can cancel the download in some browsers.
  setTimeout(() => URL.revokeObjectURL(url), 10_000);
}
