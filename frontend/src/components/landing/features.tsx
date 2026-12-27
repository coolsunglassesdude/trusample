import { ClipboardCheck, FileText, ScanSearch, Sparkles } from "lucide-react";
import { CardGrid, type GridCard } from "./card-grid";
import { LandingSection } from "./landing-section";

const features: GridCard[] = [
  {
    icon: ScanSearch,
    title: "Automated Data Quality Checks",
    description: "Detect missing values, duplicates, unusual measurements and inconsistencies.",
  },
  {
    icon: ClipboardCheck,
    title: "Methodology Validation",
    description: "Compare datasets against experimental requirements and methodology.",
  },
  {
    icon: Sparkles,
    title: "AI-Powered Explanations",
    description: "Understand detected issues, possible causes and their implications.",
  },
  {
    icon: FileText,
    title: "Research Reports",
    description: "Generate structured reports summarizing validation findings.",
  },
];

export function Features() {
  return (
    <LandingSection
      id="features"
      title="Everything you need for reliable research data."
      description="Validate research datasets, understand data quality issues and generate actionable insights."
    >
      <CardGrid cards={features} />
    </LandingSection>
  );
}
