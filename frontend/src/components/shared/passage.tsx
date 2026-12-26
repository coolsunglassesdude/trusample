import Link from "next/link";
import { documentHref } from "@/navigation/routes";
import type { ResearchPassage } from "@/types";
import { documentCategoryLabels } from "@/utils/labels";

/** A quoted passage with everything needed to find it in the original document. */
export function Passage({ projectId, passage }: { projectId: string; passage: ResearchPassage }) {
  return (
    <li className="py-4 first:pt-0 last:pb-0">
      <blockquote className="border-l-2 border-brand-accent pl-3">{passage.text}</blockquote>
      <p className="mt-2 font-semibold break-words">
        <Link
          href={documentHref(projectId, passage.documentId)}
          className="text-brand hover:underline"
        >
          {passage.filename} v{passage.documentVersion}
        </Link>
        , {passage.source}
      </p>
      <p className="mt-0.5 text-[13px] text-muted">{documentCategoryLabels[passage.category]}</p>
      <p className="mt-0.5 text-[13px] text-muted">
        Relevance {Math.round(passage.relevance * 100)}%, matched on{" "}
        {passage.matchedTerms.join(", ")}
      </p>
    </li>
  );
}
