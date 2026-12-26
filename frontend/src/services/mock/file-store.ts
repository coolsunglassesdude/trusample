import { ServiceError } from "../errors";

/** SIMULATED BACKEND. Keeps the untouched bytes of uploaded files in IndexedDB. */

const DATABASE = "trusample.mock.files";
const STORE = "files";

function openStore(): Promise<IDBDatabase> {
  return new Promise((resolve, reject) => {
    const request = window.indexedDB.open(DATABASE, 1);
    request.onupgradeneeded = () => request.result.createObjectStore(STORE);
    request.onsuccess = () => resolve(request.result);
    request.onerror = () => reject(request.error);
  });
}

async function run<T>(
  mode: IDBTransactionMode,
  action: (store: IDBObjectStore) => IDBRequest<T>,
): Promise<T> {
  try {
    const database = await openStore();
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

export async function putFile(key: string, file: Blob): Promise<void> {
  await run("readwrite", (store) => store.put(file, key));
}

export async function deleteFile(key: string): Promise<void> {
  await run("readwrite", (store) => store.delete(key));
}

export async function clearFiles(): Promise<void> {
  await run("readwrite", (store) => store.clear());
}

export function readStoredFile(key: string): Promise<Blob | undefined> {
  return run<Blob | undefined>("readonly", (store) => store.get(key));
}

/** Sample records never had a file, so they download as a note that says so. */
export async function getOriginalFile(key: string, filename: string) {
  const file = await readStoredFile(key);
  if (file) return { filename, content: file };
  const note = `"${filename}" is part of TruSample's invented sample data. There is no original file.\n`;
  return {
    filename: `${filename}.sample-note.txt`,
    content: new Blob([note], { type: "text/plain" }),
  };
}
