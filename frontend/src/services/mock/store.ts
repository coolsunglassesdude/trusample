import type { RecordStore } from "./database";
import type { FileStore } from "./file-store";
import type { Network } from "./network";

/**
 * SIMULATED BACKEND. Everything the simulated services read, write or wait for. Services are
 * created with one store and hold no other, so two sets can never touch each other's data.
 */
export interface MockStore extends RecordStore, FileStore, Network {}
