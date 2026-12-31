// IndexedDB: 'recordings' holds one row per recording, 'chunks' holds its audio pieces.
const ZorvaStore = (() => {
  let dbp = null;
  function db() {
    if (!dbp) {
      dbp = new Promise((res, rej) => {
        const r = indexedDB.open('zorva-recorder', 1);
        r.onupgradeneeded = () => {
          r.result.createObjectStore('recordings', { keyPath: 'id' });
          r.result.createObjectStore('chunks', { keyPath: ['recId', 'seq'] });
        };
        r.onsuccess = () => res(r.result);
        r.onerror = () => rej(r.error);
      });
    }
    return dbp;
  }
  const wrap = (rq) => new Promise((res, rej) => {
    rq.onsuccess = () => res(rq.result);
    rq.onerror = () => rej(rq.error);
  });
  const range = (id) => IDBKeyRange.bound([id, 0], [id, Number.MAX_SAFE_INTEGER]);
  return {
    async putRecording(rec) {
      return wrap((await db()).transaction('recordings', 'readwrite').objectStore('recordings').put(rec));
    },
    async getRecording(id) {
      return wrap((await db()).transaction('recordings').objectStore('recordings').get(id));
    },
    async listRecordings() {
      return wrap((await db()).transaction('recordings').objectStore('recordings').getAll());
    },
    async addChunk(recId, seq, blob) {
      return wrap((await db()).transaction('chunks', 'readwrite').objectStore('chunks').put({ recId, seq, blob }));
    },
    async getBlob(recId, type) {
      const rows = await wrap((await db()).transaction('chunks').objectStore('chunks').getAll(range(recId)));
      return new Blob(rows.map((r) => r.blob), { type });
    },
    async deleteRecording(id) {
      const t = (await db()).transaction(['recordings', 'chunks'], 'readwrite');
      t.objectStore('recordings').delete(id);
      t.objectStore('chunks').delete(range(id));
      return new Promise((res, rej) => {
        t.oncomplete = res;
        t.onerror = () => rej(t.error);
      });
    },
  };
})();
