/**
 * What only the operator of TruSample knows. The Privacy Policy and the Terms of Service leave out
 * what is null, and stay out of search engines until nothing is.
 *
 * Fill these in only with confirmed facts. They are published, and stay in the Git history, so a
 * home address or a personal email address does not belong here. After changing what the texts mean,
 * also increase the versions (see "Privacy, terms and AI consent" in `docs/backend-integration.md`).
 */
export const operator: Record<OperatorDetail, string | null> = {
  contactEmail: "projecttestingprem@gmail.com",
  country: "India",
  emailProvider: "Resend, a service of Plus Five Five, Inc. in the United States",
  minimumAge: "18",
  servedCountries: "India",
  governingLaw: "The law of India",
  effectiveDate: "29 December 2026",

  // Not confirmed yet.
  legalName: null,
  postalAddress: null,
  hosting: null,
  logRetention: null,
  backupRetention: null,
  legalBasis: null,
  transferSafeguards: null,
  legalReview: null,
};

type OperatorDetail =
  /** For support and privacy questions. */
  | "contactEmail"
  | "country"
  /** Provider and country. What the policy says about its storage must fit it. */
  | "emailProvider"
  /** In years. People confirm it when they sign up, but nothing checks it. */
  | "minimumAge"
  | "servedCountries"
  /** Still has to be checked in the legal review. */
  | "governingLaw"
  /** Whoever is legally responsible, who need not be the developer. */
  | "legalName"
  | "postalAddress"
  /** Of the website, the server, the database and the files, such as "Example, Mumbai (India)". */
  | "hosting"
  /** Such as "30 days". Of the hosting too: the daily cleanup only covers the database. */
  | "logRetention"
  /** Such as "35 days", for the database and the files. */
  | "backupRetention"
  /** Why the law allows each use of personal information. */
  | "legalBasis"
  /** What the law asks for when data leaves the country. */
  | "transferSafeguards"
  | "effectiveDate"
  /** Who reviewed both texts and when. Not shown. */
  | "legalReview";

/** Name and address, as far as they are confirmed. */
export const operatorIdentity = [operator.legalName, operator.postalAddress]
  .filter(Boolean)
  .join(", ");

export const isDraft = Object.values(operator).some((detail) => detail === null);
