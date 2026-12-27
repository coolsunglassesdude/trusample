import { FlaskConical, Lightbulb, SlidersHorizontal, TriangleAlert } from "lucide-react";
import { CardGrid, type GridCard } from "./card-grid";
import { LandingSection } from "./landing-section";

const benefits: GridCard[] = [
  {
    icon: FlaskConical,
    title: "Research-Focused Validation",
    description: "Checks designed around the needs of scientific datasets.",
  },
  {
    icon: TriangleAlert,
    title: "Early Error Detection",
    description: "Identify data quality issues before they affect later research stages.",
  },
  {
    icon: Lightbulb,
    title: "AI-Powered Understanding",
    description: "Get explanations of detected issues, their possible causes and implications.",
  },
  {
    icon: SlidersHorizontal,
    title: "Researcher Control",
    description:
      "Review findings and decide what corrective actions to take. Original research data is not automatically modified.",
  },
];

export function WhyTruSample() {
  return (
    <LandingSection
      id="why-trusample"
      title="More Than Data Validation. A Better Way to Understand Your Research Data."
    >
      <CardGrid cards={benefits} />
    </LandingSection>
  );
}
