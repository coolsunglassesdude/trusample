import { createApiServices } from "./api";
import type { Services } from "./contracts";
import { demoMode, demoServices } from "./demo";

/** The FastAPI backend. Demo Mode keeps its simulated services and never calls it. */
const appServices: Services = createApiServices(
  process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000/api/v1",
);

const current = () => (demoMode.isActive() ? demoServices : appServices);

/**
 * The single switch point between the application and the demo. Screens import `services` from
 * here and never from an adapter. The choice is made on every call, so it always matches the tab.
 */
export const services: Services = {
  /** Accounts are never part of the demo. */
  auth: appServices.auth,
  get dashboard() {
    return current().dashboard;
  },
  get projects() {
    return current().projects;
  },
  get documents() {
    return current().documents;
  },
  get datasets() {
    return current().datasets;
  },
  get validation() {
    return current().validation;
  },
  get explanations() {
    return current().explanations;
  },
  get reports() {
    return current().reports;
  },
  get activity() {
    return current().activity;
  },
};

export { demoMode };
export type * from "./contracts";
export { ServiceError, toServiceError } from "./errors";
