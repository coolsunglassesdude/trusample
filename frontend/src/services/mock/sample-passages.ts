import type { ResearchDocument, ResearchPassage } from "@/types";
import { toWords } from "./column-names";

/** SAMPLE DATA. Invented text standing in for passages retrieved from Project Brain documents. */
type SamplePassage = Pick<ResearchPassage, "source" | "text" | "matchedTerms" | "relevance">;

const samplePassages: Record<string, SamplePassage[]> = {
  "doc-wheat-review": [
    {
      source: "Page 4",
      text: "Sample text: grain yield tends to level off at high nitrogen rates, so small differences between the top two rates should be read with care.",
      matchedTerms: ["grain yield", "nitrogen rate"],
      relevance: 0.86,
    },
    {
      source: "Page 9",
      text: "Sample text: soil nitrate can vary strongly within one plot. A single high core may reflect a local patch rather than a handling mistake.",
      matchedTerms: ["nitrate", "core"],
      relevance: 0.79,
    },
  ],
  "doc-wheat-notes": [
    {
      source: "Section 2",
      text: "Sample text: the eastern block drains slowly after rain, which delayed field access in earlier seasons.",
      matchedTerms: ["block", "harvest date"],
      relevance: 0.64,
    },
  ],
  "doc-zebrafish-background": [
    {
      source: "Page 3",
      text: "Sample text: larvae usually move more during dark phases, and brief bursts of activity follow a sudden change in light.",
      matchedTerms: ["phase", "distance moved"],
      relevance: 0.83,
    },
    {
      source: "Page 7",
      text: "Sample text: tracking software can lose a larva near the well edge, leaving short gaps in the record.",
      matchedTerms: ["larva"],
      relevance: 0.71,
    },
  ],
  "doc-perovskite-reference": [
    {
      source: "Page 5",
      text: "Sample text: efficiency loss speeds up at high relative humidity, and unprotected films are affected first.",
      matchedTerms: ["efficiency", "relative humidity"],
      relevance: 0.81,
    },
  ],
};

/**
 * Returns passages that share a term with the dataset's columns. Uploaded documents are never
 * read, so only the sample documents have any.
 */
export function retrievePassages(
  documents: ResearchDocument[],
  projectId: string,
  experimentId: string,
  columns: string[],
): ResearchPassage[] {
  const words = new Set(columns.flatMap(toWords));
  const describesColumn = (term: string) => toWords(term).every((word) => words.has(word));
  return documents
    .filter(
      (item) =>
        item.projectId === projectId &&
        item.category === "research_context" &&
        item.status === "processed" &&
        (item.experimentId === null || item.experimentId === experimentId),
    )
    .flatMap((item) =>
      (samplePassages[item.id] ?? []).map((passage, index) => ({
        ...passage,
        id: `${item.id}-${index + 1}`,
        documentId: item.id,
        filename: item.filename,
        documentVersion: item.version,
        category: item.category,
        matchedTerms: passage.matchedTerms.filter(describesColumn),
      })),
    )
    .filter((passage) => passage.matchedTerms.length > 0)
    .sort((a, b) => b.relevance - a.relevance);
}
