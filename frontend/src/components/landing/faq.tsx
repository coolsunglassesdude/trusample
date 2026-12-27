"use client";

import { Plus } from "lucide-react";
import { useState } from "react";
import { cn } from "@/utils/cn";
import { MAX_FILE_MB, uploadFormats, type UploadKind } from "@/utils/files";
import { LandingSection } from "./landing-section";
import { Reveal } from "./reveal";

/** Taken from the upload rules, so the answer changes with them. */
function listFormats(kind: UploadKind): string {
  const names = uploadFormats[kind].map((format) => format.toUpperCase());
  return `${names.slice(0, -1).join(", ")} or ${names.at(-1)}`;
}

interface Question {
  question: string;
  answer: string;
  /** What does not work yet. Remove each one when the backend supplies it. */
  preview?: string;
}

const questions: Question[] = [
  {
    question: "What is TruSample?",
    answer:
      "TruSample is a workspace for checking the quality of research data. You keep a project's datasets and experimental methodology together, check the data against general quality rules and your own verified methodology, review each finding, and save the results as a report.",
    preview:
      "You can explore every step with sample projects. Accounts and checks on your own data are not available yet.",
  },
  {
    question: "Who is TruSample designed for?",
    answer:
      "Researchers who work with experimental or observational data in tables and want to check it before analysis. Projects can be filed under fields such as agriculture, biology, chemistry, environmental science, materials science, medicine and health, physics and psychology.",
  },
  {
    question: "What file formats does TruSample support?",
    answer: `Datasets can be ${listFormats("dataset")} files. Methodology documents can be ${listFormats("methodology")} files. Each file can be up to ${MAX_FILE_MB} MB.`,
    preview:
      "Uploaded files stay in your browser. CSV files up to 5 MB can be opened and inspected column by column. The contents of XLSX files and documents are not read yet.",
  },
  {
    question: "Does TruSample automatically modify my research data?",
    answer:
      "No. The file you upload is kept exactly as it is. Findings point to the rows concerned and never change them. You decide what to correct, and a corrected file becomes a new version beside the earlier ones.",
  },
  {
    question: "How does AI help explain data quality issues?",
    answer:
      "The checks find the issues, and AI only explains them. After a validation run, you choose what to have explained. Each explanation covers why the finding matters, possible causes, what to investigate, and its own limitations. Causes are offered as possibilities, not conclusions.",
    preview:
      "No AI model is connected yet. The explanations you see are prewritten samples that show the format.",
  },
];

export function Faq() {
  const [open, setOpen] = useState<number | null>(0);
  return (
    <LandingSection id="faq" title="Frequently Asked Questions" split>
      <Reveal className="divide-y divide-line border-y border-line">
        {questions.map((item, index) => (
          <FaqItem
            key={item.question}
            id={`faq-${index + 1}`}
            item={item}
            open={open === index}
            onToggle={() => setOpen(open === index ? null : index)}
          />
        ))}
      </Reveal>
    </LandingSection>
  );
}

interface FaqItemProps {
  id: string;
  item: Question;
  open: boolean;
  onToggle: () => void;
}

function FaqItem({ id, item, open, onToggle }: FaqItemProps) {
  return (
    <div>
      <h3>
        <button
          type="button"
          id={`${id}-question`}
          aria-expanded={open}
          aria-controls={`${id}-answer`}
          onClick={onToggle}
          className={cn(
            "flex w-full items-center justify-between gap-6 py-6 text-left text-lg font-bold transition-colors hover:text-brand",
            open && "text-brand",
          )}
        >
          {item.question}
          <span
            aria-hidden
            className={cn(
              "flex size-8 shrink-0 items-center justify-center rounded-full transition duration-300 motion-reduce:transition-none",
              open ? "rotate-45 bg-brand text-white" : "bg-brand-soft text-brand",
            )}
          >
            <Plus className="size-4" />
          </span>
        </button>
      </h3>
      {/* `invisible` keeps a closed answer away from screen readers while the height animates. */}
      <div
        id={`${id}-answer`}
        role="region"
        aria-labelledby={`${id}-question`}
        className={cn(
          "grid transition-[grid-template-rows,opacity,visibility] duration-300 ease-out motion-reduce:transition-none",
          open ? "grid-rows-[1fr] opacity-100" : "invisible grid-rows-[0fr] opacity-0",
        )}
      >
        <div className="overflow-hidden">
          <div className="max-w-3xl space-y-3 pb-7 text-base text-pretty text-muted">
            <p>{item.answer}</p>
            {item.preview && (
              <p className="border-l-2 border-mint pl-4">
                <strong className="font-bold text-ink">In this preview:</strong> {item.preview}
              </p>
            )}
          </div>
        </div>
      </div>
    </div>
  );
}
