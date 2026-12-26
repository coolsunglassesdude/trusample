import type { Services } from "./contracts";
import { mockServices } from "./mock";

/**
 * The single switch point between simulated and real data. Screens import `services`
 * from here and never from an adapter. To connect FastAPI, write an adapter that
 * implements `Services` and assign it here.
 */
export const services: Services = mockServices;

export type * from "./contracts";
export { ServiceError, toServiceError } from "./errors";
