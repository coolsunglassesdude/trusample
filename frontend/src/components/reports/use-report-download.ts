"use client";

import { useSubmission } from "@/hooks/use-submission";
import { services } from "@/services";
import { saveFile } from "@/utils/files";

export function useReportDownload() {
  const { submit, saving, failure } = useSubmission();
  return {
    downloading: saving,
    failure,
    download: (reportId: string) =>
      submit(
        () => services.reports.download(reportId),
        (file) => saveFile(file.filename, file.content),
      ),
  };
}
