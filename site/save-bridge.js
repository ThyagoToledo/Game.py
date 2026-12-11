(function () {
  "use strict";

  const IDB_NAME = "tensuragame_saves_v1";
  const IDB_STORE = "files";
  const MAX_IMPORT_BYTES = 2 * 1024 * 1024;
  const SAFE_FILENAME_RE = /^[A-Za-z0-9._-]+$/;

  let cachedPersistResult = null;

  function openSaveDb() {
    return new Promise((resolve, reject) => {
      if (!window.indexedDB) {
        reject(new Error("IndexedDB indisponivel neste navegador."));
        return;
      }
      const req = window.indexedDB.open(IDB_NAME, 1);
      req.onupgradeneeded = () => {
        const db = req.result;
        if (!db.objectStoreNames.contains(IDB_STORE)) {
          db.createObjectStore(IDB_STORE, { keyPath: "name" });
        }
      };
      req.onsuccess = () => resolve(req.result);
      req.onerror = () => reject(req.error || new Error("Falha ao abrir IndexedDB."));
    });
  }

  function isSafeFilename(name) {
    return (
      typeof name === "string"
      && name.length <= 128
      && name !== "."
      && name !== ".."
      && !name.startsWith(".")
      && !name.includes("..")
      && name !== "__proto__"
      && name !== "constructor"
      && name !== "prototype"
      // Exclude atomic write temp files (*.tmp.json) created by write_json_atomic.
      && !name.includes(".tmp")
      && SAFE_FILENAME_RE.test(name)
    );
  }

  async function readAllSaveEntries() {
    const db = await openSaveDb();
    try {
      return await new Promise((resolve, reject) => {
        const tx = db.transaction([IDB_STORE], "readonly");
        const store = tx.objectStore(IDB_STORE);
        const req = store.getAll();
        req.onsuccess = () => resolve(req.result || []);
        req.onerror = () => reject(req.error || new Error("Falha ao ler saves locais."));
      });
    } finally {
      db.close();
    }
  }

  async function writeSaveEntries(entries) {
    const db = await openSaveDb();
    try {
      await new Promise((resolve, reject) => {
        const tx = db.transaction([IDB_STORE], "readwrite");
        const store = tx.objectStore(IDB_STORE);
        for (const entry of entries) {
          store.put(entry);
        }
        tx.oncomplete = () => resolve();
        tx.onerror = () => reject(tx.error || new Error("Falha ao gravar save."));
        tx.onabort = () => reject(tx.error || new Error("Transacao de save abortada."));
      });
    } finally {
      db.close();
    }
  }

  async function hasLocalSave() {
    try {
      const entries = await readAllSaveEntries();
      return entries.some(
        (entry) =>
          entry
          && typeof entry.name === "string"
          && (entry.name === "probe_save.json" || /^slot_\d+\.json$/.test(entry.name))
      );
    } catch (err) {
      console.warn("hasLocalSave:", err);
      return false;
    }
  }

  async function requestStoragePersistence() {
    // Cache only a granted persistence decision so transient failures can be retried.
    if (cachedPersistResult && cachedPersistResult.persisted) {
      return cachedPersistResult;
    }
    if (!navigator.storage || typeof navigator.storage.persist !== "function") {
      cachedPersistResult = { supported: false, persisted: false };
      return cachedPersistResult;
    }
    try {
      const granted = await navigator.storage.persist();
      cachedPersistResult = { supported: true, persisted: Boolean(granted) };
      return cachedPersistResult;
    } catch (err) {
      console.warn("navigator.storage.persist:", err);
      return { supported: false, persisted: false };
    }
  }

  async function exportSavesJson() {
    const entries = await readAllSaveEntries();
    if (!entries.length) {
      return { exported: false, count: 0 };
    }
    const decoder = new TextDecoder("utf-8");
    const files = Object.create(null);
    let count = 0;

    for (const entry of entries) {
      if (!entry || !isSafeFilename(entry.name) || !entry.data) {
        continue;
      }
      const bytes = entry.data instanceof Uint8Array ? entry.data : new Uint8Array(entry.data);
      const rawText = decoder.decode(bytes);
      try {
        files[entry.name] = JSON.parse(rawText);
      } catch (err) {
        // Keep raw text fallback for non-JSON artifacts or partial backup recovery.
        console.warn("exportSavesJson non-JSON entry kept as text:", entry.name, err);
        files[entry.name] = rawText;
      }
      count += 1;
    }

    const bundle = {
      version: 1,
      exportedAt: new Date().toISOString(),
      files,
    };
    const blob = new Blob([JSON.stringify(bundle, null, 2)], { type: "application/json" });
    const url = URL.createObjectURL(blob);
    const link = document.createElement("a");
    link.href = url;
    link.download = "tensuragame-save-backup.json";
    document.body.appendChild(link);
    link.click();
    link.remove();
    URL.revokeObjectURL(url);
    return { exported: count > 0, count };
  }

  async function importSavesJson(file, gameFrame) {
    if (!file) {
      return { imported: false, count: 0 };
    }
    if (file.size > MAX_IMPORT_BYTES) {
      throw new Error("Arquivo excede o limite de 2 MB.");
    }
    const raw = await file.text();
    const parsed = JSON.parse(raw);
    if (
      !parsed
      || typeof parsed !== "object"
      || Array.isArray(parsed)
      || !parsed.files
      || typeof parsed.files !== "object"
      || Array.isArray(parsed.files)
    ) {
      throw new Error("Formato de backup invalido.");
    }

    const MAX_IMPORT_FILES = 32;
    const encoder = new TextEncoder();
    const entries = [];
    let totalBytes = 0;
    for (const [name, content] of Object.entries(parsed.files)) {
      if (entries.length >= MAX_IMPORT_FILES) {
        throw new Error("Backup excede o limite de arquivos permitidos.");
      }
      if (!isSafeFilename(name) || !name.endsWith(".json")) {
        continue;
      }
      const serialized = typeof content === "string" ? content : JSON.stringify(content, null, 2);
      const encoded = encoder.encode(serialized);
      totalBytes += encoded.byteLength;
      if (totalBytes > MAX_IMPORT_BYTES) {
        throw new Error("Conteudo expandido excede o limite de 2 MB.");
      }
      entries.push({ name, data: encoded });
    }
    if (!entries.length) {
      throw new Error("Nenhum arquivo de save valido encontrado no backup.");
    }

    await writeSaveEntries(entries);
    if (gameFrame && gameFrame.contentWindow && typeof gameFrame.contentWindow.tensuraIdbRestore === "function") {
      // Match Pygbag Emscripten MEMFS default app assets path for /saves.
      const targetDir = gameFrame.contentWindow.__tensuraSavesDir || "/data/data/gamepy/assets/saves";
      await gameFrame.contentWindow.tensuraIdbRestore(targetDir);
    }
    return { imported: true, count: entries.length };
  }

  async function fetchRanking(arco, limite) {
    // Ranking backend (/api/ranking) is enabled in Stage 5; degrade gracefully when offline/404.
    const query = new URLSearchParams({
      arco: String(arco || "caverna"),
      limite: String(limite || 20),
    });
    try {
      const resp = await fetch(`/api/ranking?${query.toString()}`, { method: "GET" });
      if (!resp.ok) {
        return { ok: false, items: [], status: resp.status };
      }
      const payload = await resp.json();
      return { ok: true, items: Array.isArray(payload.items) ? payload.items : [] };
    } catch (err) {
      console.warn("fetchRanking:", err);
      return { ok: false, items: [] };
    }
  }

  window.tensuraSaveBridge = {
    hasLocalSave,
    requestStoragePersistence,
    exportSavesJson,
    importSavesJson,
    fetchRanking,
  };
})();
