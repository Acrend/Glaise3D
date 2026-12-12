const NAME = 'glaise3d.textile';
const STORE = 'screenshots';
let opening: Promise<IDBDatabase> | undefined;

function screenshots(): Promise<IDBDatabase> {
  return (opening ??= new Promise((resolve, reject) => {
    const request = indexedDB.open(NAME, 1);
    request.onupgradeneeded = () => request.result.createObjectStore(STORE);
    request.onsuccess = () => resolve(request.result);
    request.onerror = () => reject(request.error);
  }));
}

export async function savedScreenshot(id: string): Promise<string | undefined> {
  try {
    const db = await screenshots();
    return await new Promise((resolve, reject) => {
      const request = db.transaction(STORE).objectStore(STORE).get(id);
      request.onsuccess = () => resolve(request.result);
      request.onerror = () => reject(request.error);
    });
  } catch {
    return undefined;
  }
}

export async function saveScreenshot(id: string, image: string) {
  try {
    const db = await screenshots();
    await new Promise<void>((resolve, reject) => {
      const transaction = db.transaction(STORE, 'readwrite');
      transaction.objectStore(STORE).put(image, id);
      transaction.oncomplete = () => resolve();
      transaction.onabort = () => reject(transaction.error);
    });
  } catch {
    // An in-memory screenshot remains usable if browser storage is disabled or full.
  }
}
