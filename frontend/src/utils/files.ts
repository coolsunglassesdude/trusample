/** Working limit until the backend defines one. See docs/backend-integration.md. */
export const MAX_FILE_MB = 50;

export interface RejectedFile {
  filename: string;
  reason: string;
}

export function fileExtension(filename: string): string {
  const dot = filename.lastIndexOf(".");
  return dot > 0 ? filename.slice(dot + 1).toLowerCase() : "";
}

/** Sorts chosen files into those that can be uploaded and those that cannot, with a reason. */
export function checkFiles(files: File[], extensions: readonly string[]) {
  const accepted: File[] = [];
  const rejected: RejectedFile[] = [];
  for (const file of files) {
    let reason: string | null = null;
    if (!extensions.includes(fileExtension(file.name))) reason = "this file type is not supported";
    else if (file.size === 0) reason = "the file is empty";
    else if (file.size > MAX_FILE_MB * 1024 * 1024) reason = `larger than ${MAX_FILE_MB} MB`;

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
