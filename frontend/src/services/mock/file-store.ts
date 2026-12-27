import { ServiceError } from "../errors";

/** SIMULATED BACKEND. Keeps the untouched bytes of uploaded files in IndexedDB. */

const STORE = "files";

export interface FileStore {
  putFile: (key: string, file: Blob) => Promise<void>;
  deleteFile: (key: string) => Promise<void>;
  clearFiles: () => Promise<void>;
  readStoredFile: (key: string) => Promise<Blob | undefined>;
  getOriginalFile: (key: string, filename: string) => Promise<{ filename: string; content: Blob }>;
}

function openStore(database: string): Promise<IDBDatabase> {
  return new Promise((resolve, reject) => {
    const request = window.indexedDB.open(database, 1);
    request.onupgradeneeded = () => request.result.createObjectStore(STORE);
    request.onsuccess = () => resolve(request.result);
    request.onerror = () => reject(request.error);
  });
}

async function run<T>(
  name: string,
  mode: IDBTransactionMode,
  action: (store: IDBObjectStore) => IDBRequest<T>,
): Promise<T> {
  try {
    const database = await openStore(name);
    try {
      return await new Promise<T>((resolve, reject) => {
        const transaction = database.transaction(STORE, mode);
        const request = action(transaction.objectStore(STORE));
        transaction.oncomplete = () => resolve(request.result);
        transaction.onerror = () => reject(transaction.error);
        transaction.onabort = () => reject(transaction.error);
      });
    } finally {
      database.close();
    }
  } catch {
    throw new ServiceError("unknown", "This browser could not store or read the file.");
  }
}

/** Deletes files whose stored key falls in a range. */
export function deleteFileRange(database: string, range: IDBKeyRange): Promise<undefined> {
  return run(database, "readwrite", (store) => store.delete(range));
}

/** `getScope` starts every key, so stores that share a database cannot reach each other's files. */
export function createFileStore(database: string, getScope: () => string = () => ""): FileStore {
  const readStoredFile = async (key: string) => {
    const scoped = getScope() + key;
    return run<Blob | undefined>(database, "readonly", (store) => store.get(scoped));
  };
  return {
    readStoredFile,

    async putFile(key, file) {
      const scoped = getScope() + key;
      await run(database, "readwrite", (store) => store.put(file, scoped));
    },

    async deleteFile(key) {
      const scoped = getScope() + key;
      await run(database, "readwrite", (store) => store.delete(scoped));
    },

    async clearFiles() {
      const scope = getScope();
      await deleteFileRange(database, IDBKeyRange.bound(scope, `${scope}\uffff`));
    },

    /** Sample records never had a file, so they download as a note that says so. */
    async getOriginalFile(key, filename) {
      const file = await readStoredFile(key);
      if (file) return { filename, content: file };
      const note = `"${filename}" is part of TruSample's invented sample data. There is no original file.\n`;
      return {
        filename: `${filename}.sample-note.txt`,
        content: new Blob([note], { type: "text/plain" }),
      };
    },
  };
}
