export type ServiceErrorCode =
  | "not_found"
  | "unauthenticated"
  | "forbidden"
  | "invalid"
  | "unavailable"
  | "unknown";

/** The only error type screens handle. Every service adapter must map its failures to it. */
export class ServiceError extends Error {
  constructor(
    readonly code: ServiceErrorCode,
    message: string,
  ) {
    super(message);
    this.name = "ServiceError";
  }
}

export function toServiceError(error: unknown): ServiceError {
  if (error instanceof ServiceError) return error;
  return new ServiceError("unknown", "Something went wrong. Try again.");
}
