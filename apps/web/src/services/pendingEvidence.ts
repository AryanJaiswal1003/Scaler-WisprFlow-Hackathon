const DB_NAME = "nagarsuno-pending-evidence"
const STORE_NAME = "files"
const PENDING_KEY = "current"

function database(): Promise<IDBDatabase> {
  return new Promise((resolve, reject) => {
    if (typeof indexedDB === "undefined") {
      reject(new Error("File storage is unavailable in this browser."))
      return
    }
    const request = indexedDB.open(DB_NAME, 1)
    request.onupgradeneeded = () => {
      const db = request.result
      if (!db.objectStoreNames.contains(STORE_NAME)) db.createObjectStore(STORE_NAME)
    }
    request.onerror = () => reject(request.error ?? new Error("Could not open file storage."))
    request.onsuccess = () => resolve(request.result)
  })
}

function withStore<T>(mode: IDBTransactionMode, run: (store: IDBObjectStore) => IDBRequest<T>): Promise<T> {
  return database().then((db) => new Promise<T>((resolve, reject) => {
    const transaction = db.transaction(STORE_NAME, mode)
    const request = run(transaction.objectStore(STORE_NAME))
    request.onerror = () => reject(request.error ?? new Error("Pending evidence storage failed."))
    request.onsuccess = () => resolve(request.result)
    transaction.oncomplete = () => db.close()
    transaction.onerror = () => {
      db.close()
      reject(transaction.error ?? new Error("Pending evidence storage failed."))
    }
  }))
}

export function savePendingEvidence(file: File) {
  return withStore("readwrite", (store) => store.put(file, PENDING_KEY))
}

export function loadPendingEvidence() {
  return withStore<File | undefined>("readonly", (store) => store.get(PENDING_KEY))
}

export function clearPendingEvidence() {
  return withStore("readwrite", (store) => store.delete(PENDING_KEY))
}
