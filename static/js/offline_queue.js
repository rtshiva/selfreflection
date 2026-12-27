const DB_NAME = "judgment_offline_queue";
const STORE_NAME = "mutations";

function openDb() {
  return new Promise((resolve, reject) => {
    const req = indexedDB.open(DB_NAME, 1);
    req.onupgradeneeded = () => {
      const db = req.result;
      if (!db.objectStoreNames.contains(STORE_NAME)) {
        db.createObjectStore(STORE_NAME, { keyPath: "id", autoIncrement: true });
      }
    };
    req.onsuccess = () => resolve(req.result);
    req.onerror = () => reject(req.error);
  });
}

export function makeMutationId() {
  if (crypto?.randomUUID) return crypto.randomUUID();
  return `m-${Date.now()}-${Math.random().toString(16).slice(2)}`;
}

export async function enqueueMutation(path, method, body) {
  const db = await openDb();
  return new Promise((resolve, reject) => {
    const tx = db.transaction(STORE_NAME, "readwrite");
    tx.objectStore(STORE_NAME).add({ path, method, body, created_at: Date.now() });
    tx.oncomplete = () => resolve(true);
    tx.onerror = () => reject(tx.error);
  });
}

export async function listQueuedMutations() {
  const db = await openDb();
  return new Promise((resolve, reject) => {
    const tx = db.transaction(STORE_NAME, "readonly");
    const req = tx.objectStore(STORE_NAME).getAll();
    req.onsuccess = () => resolve(req.result || []);
    req.onerror = () => reject(req.error);
  });
}

async function removeQueuedMutation(id) {
  const db = await openDb();
  return new Promise((resolve, reject) => {
    const tx = db.transaction(STORE_NAME, "readwrite");
    tx.objectStore(STORE_NAME).delete(id);
    tx.oncomplete = () => resolve(true);
    tx.onerror = () => reject(tx.error);
  });
}

export async function flushOfflineQueue(apiFn) {
  if (!navigator.onLine) return 0;
  let items = [];
  try {
    items = await listQueuedMutations();
  } catch {
    return 0;
  }
  let flushed = 0;
  for (const item of items) {
    try {
      await apiFn(item.path, { method: item.method, body: JSON.stringify(item.body) }, false, false);
      await removeQueuedMutation(item.id);
      flushed += 1;
    } catch (err) {
      const s = err?.status;
      // Drop permanent 4xx errors so one bad item never stalls the FIFO queue forever
      if (s && s >= 400 && s < 500 && s !== 401 && s !== 408 && s !== 429) {
        await removeQueuedMutation(item.id);
        continue;
      }
      break;
    }
  }
  return flushed;
}
