import Link from "next/link";

export interface MetadataItem {
  label: string;
  value: string;
  href?: string;
}

/** Short facts under a page title, such as the file, experiment or run. */
export function MetadataList({ items }: { items: MetadataItem[] }) {
  return (
    <dl className="mt-3 flex flex-wrap gap-x-6 gap-y-1 text-[13px]">
      {items.map((item) => (
        <div key={item.label} className="flex min-w-0 gap-1.5">
          <dt className="shrink-0 text-muted">{item.label}</dt>
          <dd className="min-w-0 font-semibold wrap-anywhere">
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
  );
}
