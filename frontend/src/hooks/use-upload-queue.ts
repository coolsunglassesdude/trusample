"use client";

import { useRef, useState } from "react";
import { type ProgressListener, toServiceError } from "@/services";

export type UploadStatus = "waiting" | "uploading" | "uploaded" | "failed";

export interface UploadItem<Input, Result> {
  id: string;
  file: File;
  input: Input;
  status: UploadStatus;
  /** From 0 to 1. */
  progress: number;
  error?: string;
  result?: Result;
}

interface UploadQueueOptions<Input, Result> {
  upload: (file: File, input: Input, onProgress: ProgressListener) => Promise<Result>;
  onUploaded: (result: Result) => void;
}

/** Uploads files one at a time. A failed file keeps its details and can be retried. */
export function useUploadQueue<Input, Result>({
  upload,
  onUploaded,
}: UploadQueueOptions<Input, Result>) {
  const [items, setItems] = useState<UploadItem<Input, Result>[]>([]);
  const waiting = useRef<UploadItem<Input, Result>[]>([]);
  const running = useRef(false);

  function update(id: string, changes: Partial<UploadItem<Input, Result>>) {
    setItems((current) =>
      current.map((item) => (item.id === id ? { ...item, ...changes } : item)),
    );
  }

  async function run() {
    if (running.current) return;
    running.current = true;
    for (let next = waiting.current.shift(); next; next = waiting.current.shift()) {
      const { id, file, input } = next;
      update(id, { status: "uploading", progress: 0, error: undefined });
      try {
        const result = await upload(file, input, (progress) => update(id, { progress }));
        update(id, { status: "uploaded", progress: 1, result });
        onUploaded(result);
      } catch (error) {
        update(id, { status: "failed", error: toServiceError(error).message });
      }
    }
    running.current = false;
  }

  function add(entries: { file: File; input: Input }[]) {
    const added = entries.map((entry) => ({
      ...entry,
      id: crypto.randomUUID(),
      status: "waiting" as const,
      progress: 0,
    }));
    setItems((current) => [...current, ...added]);
    waiting.current.push(...added);
    void run();
  }

  function retry(id: string) {
    const item = items.find((candidate) => candidate.id === id);
    if (item?.status !== "failed") return;
    update(id, { status: "waiting", progress: 0, error: undefined });
    waiting.current.push(item);
    void run();
  }

  function remove(id: string) {
    waiting.current = waiting.current.filter((item) => item.id !== id);
    setItems((current) => current.filter((item) => item.id !== id));
  }

  return { items, add, retry, remove };
}
