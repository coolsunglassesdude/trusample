export type DocumentCategory = "methodology" | "research_context";

export type DocumentStatus = "processing" | "processed" | "needs_review" | "failed";

export interface ResearchDocument {
  id: string;
  projectId: string;
  /** Methodology can belong to one experiment. Null means it applies project-wide. */
  experimentId: string | null;
  category: DocumentCategory;
  filename: string;
  version: number;
  uploadedAt: string;
  status: DocumentStatus;
  /** Only methodology is verified. Research context never becomes a validation rule. */
  verified: boolean | null;
}

/** An exact methodology version, as shown next to experiments and runs. */
export interface MethodologyRef {
  documentId: string;
  filename: string;
  version: number;
  verified: boolean;
}

export type ProjectBrainStatus = "empty" | "processing" | "needs_review" | "ready";

export interface ProjectBrainSummary {
  status: ProjectBrainStatus;
  totalDocuments: number;
  methodologyDocuments: number;
  contextDocuments: number;
}
