"use client";

import { useSubmission } from "@/hooks/use-submission";
import { services } from "@/services";
import type { ReportSummary } from "@/types";
import { saveFile } from "@/utils/files";

export function useReportDownload() {
  const { submit, saving, failure } = useSubmission();
  return {
    downloading: saving,
    failure,
    download: ({ projectId, id }: ReportSummary) =>
      submit(
        () => services.reports.download(projectId, id),
        (file) => saveFile(file.filename, file.content),
      ),
  };
}
