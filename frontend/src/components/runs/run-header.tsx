import Link from "next/link";
import type { ReactNode } from "react";
import { PageHeader } from "@/components/shared/page-header";
import { datasetHref, documentHref } from "@/navigation/routes";
import type { RunResults } from "@/types";
import { formatDateTime } from "@/utils/format";

interface RunHeaderProps {
  title: string;
  projectName?: string;
  results: RunResults;
  status: ReactNode;
  actions?: ReactNode;
}

/** Names the exact run and versions a screen is about, with links to each of them. */
export function RunHeader({ title, projectName, results, status, actions }: RunHeaderProps) {
  const { run, experimentName } = results;
  const { dataset, methodology } = run;
  const metadata = [
    { label: "Run", value: run.id },
    {
      label: "Dataset",
      value: `${dataset.name} v${dataset.version}`,
      href: datasetHref(run.projectId, dataset.datasetId, dataset.version),
    },
    { label: "Experiment", value: experimentName },
    methodology
      ? {
          label: "Methodology",
          value: `${methodology.filename} v${methodology.version}`,
          href: documentHref(run.projectId, methodology.documentId),
        }
      : { label: "Methodology", value: "Not used" },
    ...(run.completedAt
      ? [{ label: "Finished", value: formatDateTime(run.completedAt) }]
      : [{ label: "Started", value: formatDateTime(run.startedAt) }]),
  ];
  return (
    <PageHeader context={projectName} title={title} status={status} actions={actions}>
      <dl className="mt-3 flex flex-wrap gap-x-6 gap-y-1 text-[13px]">
        {metadata.map((item) => (
          <div key={item.label} className="flex min-w-0 gap-1.5">
            <dt className="text-muted">{item.label}</dt>
            <dd className="font-semibold break-words">
              {item.href ? (
                <Link href={item.href} className="text-brand hover:underline">
                  {item.value}
                </Link>
              ) : (
                item.value
              )}
            </dd>
          </div>
        ))}
      </dl>
    </PageHeader>
  );
}
