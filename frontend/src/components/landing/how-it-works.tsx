import {
  FileText,
  FolderPlus,
  type LucideIcon,
  ShieldCheck,
  Sparkles,
  Upload,
} from "lucide-react";
import { FramedIcon } from "./framed-icon";
import { LandingSection } from "./landing-section";
import { Reveal } from "./reveal";

const steps: { icon: LucideIcon; title: string; description: string }[] = [
  {
    icon: FolderPlus,
    title: "Create a Project",
    description: "Set up a dedicated workspace for your research.",
  },
  {
    icon: Upload,
    title: "Upload Research Data",
    description: "Bring your research datasets into TruSample.",
  },
  {
    icon: ShieldCheck,
    title: "Validate Data",
    description: "Run automated checks to identify potential data quality issues.",
  },
  {
    icon: Sparkles,
    title: "Get AI-Generated Explanations",
    description: "Understand detected issues, possible causes and implications.",
  },
  {
    icon: FileText,
    title: "Generate Reports",
    description: "Create structured reports of your validation findings.",
  },
];

export function HowItWorks() {
  return (
    <LandingSection
      id="how-it-works"
      title="How It Works"
      description="Five steps from a new project to a report of your findings."
      tinted
    >
      <ol className="grid lg:grid-cols-5 lg:gap-x-6">
        {steps.map((step, index) => (
          <Reveal
            as="li"
            key={step.title}
            index={index * 2}
            className="group relative flex gap-5 pb-12 last:pb-0 lg:flex-col lg:gap-7 lg:pb-0"
          >
            {/* Runs from this number to the next one: down on narrow screens, across on wide ones. */}
            {index < steps.length - 1 && (
              <span
                aria-hidden
                className="landing-line absolute top-12 bottom-2 left-[19px] w-0.5 rounded-full bg-mint lg:top-[19px] lg:-right-4 lg:bottom-auto lg:left-12 lg:h-0.5 lg:w-auto"
              />
            )}
            <span
              aria-hidden
              className="flex size-10 shrink-0 items-center justify-center rounded-full bg-brand font-bold text-white tabular-nums"
            >
              {index + 1}
            </span>
            <div>
              <FramedIcon icon={step.icon} />
              <h3 className="mt-4 text-lg leading-snug font-bold text-balance">{step.title}</h3>
              <p className="mt-2 text-[15px] text-pretty text-muted">{step.description}</p>
            </div>
          </Reveal>
        ))}
      </ol>
    </LandingSection>
  );
}
