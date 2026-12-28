/**
 * Recordings that still have to be sent, saved in the browser (IndexedDB).
 *
 * The customer says "send" and leaves. If the Wi-Fi is down, nobody is there to try again. So we
 * save first and send later, as often as needed.
 */

import type { Schemas } from "@/lib/api/client";
import { ApiError, callApi } from "@/lib/api/client";
import type { Recording } from "./recorder";

/** Which privacy notice the customer saw. A new text needs a new number. */
export const CONSENT_VERSION = "v1";

const STORE = "recordings";
// The notice promises this. It is also true for a tablet that lies in a drawer.
const KEEP_MS = 30 * 24 * 60 * 60 * 1000;
const UPLOAD_TIMEOUT_MS = 60_000;

export type WaitingRecording = {
  id: string;
  restaurantId: string;
  // Bytes and not a Blob: some versions of Safari can't save a Blob.
  bytes: ArrayBuffer;
  type: string;
  consentVersion: string;
  savedAt: number;
};

/** After this, the recording is safe. If the browser can't save it, we send it at once. */
export async function putInOutbox(recording: Recording, restaurantId: string): Promise<void> {
  const waiting: WaitingRecording = {
    id: recording.id,
    restaurantId,
    bytes: await recording.audio.arrayBuffer(),
    type: recording.audio.type,
    consentVersion: CONSENT_VERSION,
    savedAt: Date.now(),
  };
  try {
    await withStore("readwrite", (store) => store.put(waiting));
  } catch {
    if (!(await send(waiting))) throw new Error("not saved and not sent");
  }
}

let running: Promise<void> | null = null;

/** Tries to send everything that waits. Called often, but only one round runs at a time. */
export function emptyOutbox(restaurantId: string): Promise<void> {
  running ??= sendAll(restaurantId).finally(() => {
    running = null;
  });
  return running;
}

async function sendAll(restaurantId: string): Promise<void> {
  const waiting: WaitingRecording[] = await withStore("readonly", (store) => store.getAll());
  for (const recording of waiting) {
    const tooOld = Date.now() - recording.savedAt > KEEP_MS;
    const forSomeoneElse = recording.restaurantId !== restaurantId;
    if (tooOld || forSomeoneElse || (await send(recording))) {
      await withStore("readwrite", (store) => store.delete(recording.id));
    } else {
      return; // no connection now, so the others would fail too
    }
  }
}

/** True means: we are finished with this one. False means: try again later. */
async function send(recording: WaitingRecording): Promise<boolean> {
  const form = new FormData();
  form.set("client_submission_id", recording.id);
  form.set("consent_version", recording.consentVersion);
  form.set("audio", new Blob([recording.bytes], { type: recording.type }), "recording");
  try {
    await callApi<Schemas["UploadAnswer"]>("/feedback", {
      method: "POST",
      body: form,
      signal: AbortSignal.timeout(UPLOAD_TIMEOUT_MS),
    });
    return true;
  } catch (error) {
    // These answers are about the file. It would be refused again and again, and block the others.
    return error instanceof ApiError && [413, 415, 422].includes(error.status);
  }
}

function openDatabase(): Promise<IDBDatabase> {
  const request = indexedDB.open("dinevoice", 1);
  request.onupgradeneeded = () => request.result.createObjectStore(STORE, { keyPath: "id" });
  return finished(request);
}

async function withStore<Result>(
  mode: IDBTransactionMode,
  action: (store: IDBObjectStore) => IDBRequest<Result>,
): Promise<Result> {
  const database = await openDatabase();
  try {
    const transaction = database.transaction(STORE, mode);
    const request = action(transaction.objectStore(STORE));
    // The request is ready a little earlier, but only now it is really on the disk.
    await new Promise<void>((resolve, reject) => {
      transaction.oncomplete = () => resolve();
      transaction.onabort = () => reject(transaction.error);
    });
    return request.result;
  } finally {
    database.close();
  }
}

/** IndexedDB is older than promises. */
function finished<Result>(request: IDBRequest<Result>): Promise<Result> {
  return new Promise((resolve, reject) => {
    request.onsuccess = () => resolve(request.result);
    request.onerror = () => reject(request.error);
  });
}
