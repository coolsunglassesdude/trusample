/**
 * What only the operator of TruSample knows. The Privacy Policy and the Terms of Service show
 * everything that is null as missing, and call themselves drafts until nothing is.
 *
 * Fill these in only with facts. After changing what the texts mean, also increase the versions
 * (see "Privacy, terms and AI consent" in `docs/backend-integration.md`).
 */
export const operator: Record<OperatorDetail, string | null> = {
  legalName: null,
  postalAddress: null,
  country: null,
  contactEmail: null,
  hosting: null,
  emailProvider: null,
  logRetention: null,
  backupRetention: null,
  legalBasis: null,
  minimumAge: null,
  servedCountries: null,
  governingLaw: null,
  effectiveDate: null,
  legalReview: null,
};

export type OperatorDetail =
  | "legalName"
  | "postalAddress"
  | "country"
  | "contactEmail"
  /** Provider and country, such as "Example Hosting, Germany". */
  | "hosting"
  /** Provider and country. */
  | "emailProvider"
  /** Such as "30 days". */
  | "logRetention"
  /** Such as "35 days". */
  | "backupRetention"
  /** Why the law allows each use of personal information, where the law asks for a reason. */
  | "legalBasis"
  /** In years. */
  | "minimumAge"
  | "servedCountries"
  | "governingLaw"
  | "effectiveDate"
  /** Who reviewed both texts and when. It is not shown. */
  | "legalReview";

export const isDraft = Object.values(operator).some((detail) => detail === null);
