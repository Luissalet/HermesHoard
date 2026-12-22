// What is left in the notebook is written to this phone before it is shown as saved, and goes away from here only days after the
// server said it has it whole, having asked again. The page and the service worker share this file: with the app closed, the worker sends.
(function (self) {
  "use strict";
  const DB = "hermes-cuaderno", API = "/api/journal/", MB = 1024 * 1024;
  const FIRST_PIECE = 384 * 1024, SMALLEST = 64 * 1024, LARGEST = 4 * MB;
  const SEND_FIRST = 2200, THUMB = 480;                     // longest side of the copy that goes ahead of a heavy photo, and of the one shown here
  const KEEP_FOR = 3 * 864e5, KEEP_UP_TO = 1000 * MB, REVIEW = 3600000;      // what was sent stays here this long, or up to this much
  const RESERVE = 32 * MB;                                  // room put by for the day the phone is full: some photos more
  const channel = "BroadcastChannel" in self ? new BroadcastChannel("hermes-cuaderno") : null;
  const tell = (what) => { channel?.postMessage(what); self.dispatchEvent?.(new CustomEvent("cuaderno", { detail: what })); };

  // ---- the phone's own storage
  let opened = null;
  function open() {
    opened ||= new Promise((resolve, reject) => {
      const ask = indexedDB.open(DB, 1);
      ask.onupgradeneeded = () => {
        const db = ask.result;
        db.createObjectStore("items", { keyPath: "id" });
        db.createObjectStore("blobs", { keyPath: "key" });
        db.createObjectStore("pieces", { autoIncrement: true }).createIndex("rec", "rec");
        db.createObjectStore("kv");
      };
      ask.onsuccess = () => {
        const db = ask.result;
        db.onversionchange = () => { db.close(); opened = null; };
        db.onclose = () => { opened = null; };
        resolve(db);
      };
      ask.onerror = () => { opened = null; reject(ask.error); };
    });
    return opened;
  }
  const done = (request) => new Promise((resolve, reject) => { request.onsuccess = () => resolve(request.result); request.onerror = () => reject(request.error); });
  // Resolves when the change is on the disk, not when it was asked for. With the phone full, what home already has makes room.
  async function tx(stores, mode, run) {
    let full = null;
    for (let i = 0; i < 8; i += 1) {
      try { return await once(stores, mode, run); } catch (error) {
        if (error?.name !== "QuotaExceededError" || !full && !await makeRoom().catch(() => 0)) throw error;
        full = error;
        if (i) tell({ what: "room" });
        await new Promise((r) => setTimeout(r, i ? 2500 : 700));     // the browser takes a moment to give back what was let go
      }
    }
    throw full;
  }
  async function once(stores, mode, run) {
    const db = await open();
    return new Promise((resolve, reject) => {
      let t;
      try { t = db.transaction(stores, mode, { durability: "strict" }); } catch (error) { opened = null; reject(error); return; }
      let out;
      t.oncomplete = () => resolve(out);
      t.onabort = () => reject(t.error || new Error("aborted"));
      Promise.resolve(run(...stores.map((s) => t.objectStore(s)))).then((value) => { out = value; }, (error) => { try { t.abort(); } catch { /* already over */ } reject(error); });
    });
  }
  const get = (store, key) => tx([store], "readonly", (s) => done(s.get(key)));
  const setting = (key, value) => value === undefined ? get("kv", key) : tx(["kv"], "readwrite", (s) => done(s.put(value, key)));
  const newId = () => "m" + (crypto.randomUUID ? crypto.randomUUID().replace(/-/g, "") : [...crypto.getRandomValues(new Uint8Array(16))].map((b) => b.toString(16).padStart(2, "0")).join(""));
  async function change(id, edit) {
    return tx(["items"], "readwrite", async (items) => {
      const item = await done(items.get(id));
      if (!item) return null;
      edit(item);
      await done(items.put(item));
      return item;
    });
  }

  // ---- when and where, as the camera wrote it (a JPEG's EXIF)
  function exif(buffer) {
    const out = {};
    try {
      const v = new DataView(buffer, 0, Math.min(buffer.byteLength, 512 * 1024));
      if (v.getUint16(0) !== 0xffd8) return out;
      let at = 2;
      while (at + 10 < v.byteLength) {
        const mark = v.getUint16(at), size = v.getUint16(at + 2);
        if (mark === 0xffe1 && v.getUint32(at + 4) === 0x45786966) break;
        if ((mark & 0xff00) !== 0xff00 || mark === 0xffda) return out;
        at += 2 + size;
      }
      const base = at + 10, little = v.getUint16(base) === 0x4949;
      const u16 = (o) => v.getUint16(base + o, little), u32 = (o) => v.getUint32(base + o, little);
      const read = (o) => {
        const type = u16(o + 2), count = u32(o + 4), bytes = [0, 1, 1, 2, 4, 8][type] * count, from = bytes > 4 ? u32(o + 8) : o + 8;
        if (type === 2) { let s = ""; for (let i = 0; i < Math.min(count, 60); i += 1) { const c = v.getUint8(base + from + i); if (!c) break; s += String.fromCharCode(c); } return s; }
        if (type === 5) return Array.from({ length: Math.min(count, 4) }, (_, i) => u32(from + i * 8) / (u32(from + i * 8 + 4) || 1));
        return type === 3 ? u16(from) : u32(from);
      };
      const folder = (o) => { const map = {}; if (!o || base + o + 2 > v.byteLength) return map; const n = u16(o); for (let i = 0; i < n && i < 200; i += 1) map[u16(o + 2 + i * 12)] = o + 2 + i * 12; return map; };
      const main = folder(u32(4)), inner = main[0x8769] ? folder(read(main[0x8769])) : {}, gps = main[0x8825] ? folder(read(main[0x8825])) : {};
      const text = [inner[0x9003], inner[0x9004], main[0x0132]].filter(Boolean).map(read).find((s) => /^\d{4}:\d\d:\d\d \d\d:\d\d:\d\d/.test(s) && !s.startsWith("0000"));
      if (text) out.local = text.slice(0, 10).replace(/:/g, "-") + "T" + text.slice(11, 19);
      const zone = [inner[0x9011], inner[0x9010]].filter(Boolean).map(read).find((s) => /^[+-]\d\d:\d\d/.test(s));
      if (zone) out.offset = (Number(zone.slice(1, 3)) * 60 + Number(zone.slice(4, 6))) * (zone[0] === "-" ? -1 : 1);
      if (gps[2] && gps[4]) {
        const angle = (o, ref, minus) => { const [d, m, s] = read(o); const n = d + (m || 0) / 60 + (s || 0) / 3600; return ref && read(ref) === minus ? -n : n; };
        const lat = angle(gps[2], gps[1], "S"), lon = angle(gps[4], gps[3], "W");
        if (Number.isFinite(lat) && Number.isFinite(lon) && (Math.abs(lat) > 1e-6 || Math.abs(lon) > 1e-6)) Object.assign(out, { lat, lon });
      }
    } catch { /* cut short or unusual: the clock of the phone decides */ }
    return out;
  }
  const pad = (n) => String(n).padStart(2, "0");
  const wall = (d) => `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}T${pad(d.getHours())}:${pad(d.getMinutes())}:${pad(d.getSeconds())}`;
  const moment = (d = new Date()) => ({ local: wall(d), offset: -d.getTimezoneOffset() });
  const dayOf = (local) => { const d = new Date(local.slice(0, 19)); d.setHours(d.getHours() - 4); return wall(d).slice(0, 10); };

  // ---- keeping
  const TYPES = { jpg: "image/jpeg", jpeg: "image/jpeg", png: "image/png", webp: "image/webp", heic: "image/heic", heif: "image/heif", avif: "image/avif", gif: "image/gif",
    webm: "audio/webm", ogg: "audio/ogg", opus: "audio/ogg", oga: "audio/ogg", m4a: "audio/mp4", mp3: "audio/mpeg", wav: "audio/wav", aac: "audio/aac", amr: "audio/amr", mp4: "video/mp4", mov: "video/quicktime" };
  function typeOf(file) {
    const own = (file.type || "").split(";")[0].toLowerCase();
    return own && own !== "application/octet-stream" ? own : TYPES[(file.name || "").split(".").pop().toLowerCase()] || own;
  }
  const kindOf = (type) => type.startsWith("image/") ? "photo" : type.startsWith("audio/") ? "voice" : type.startsWith("video/") ? "video" : "";
  async function sum(bytes) {
    try { return [...new Uint8Array(await crypto.subtle.digest("SHA-256", bytes))].map((b) => b.toString(16).padStart(2, "0")).join(""); } catch { return ""; }
  }
  // A file of the phone. Its bytes are copied: the original may move or vanish from the gallery later.
  async function addFile(file, source, extra = {}) {
    const type = typeOf(file), kind = extra.kind || kindOf(type);
    if (!kind) throw new Error("type");
    const bytes = await file.arrayBuffer();
    if (!bytes.byteLength) throw new Error("empty");
    const sha = await sum(bytes);
    if (sha) {
      const known = await get("kv", "sha:" + sha);
      if (known && await get("items", known.id)) return { id: known.id, again: true };
    }
    const said = kind === "photo" ? exif(bytes) : {};
    const own = said.local ? { local: said.local, offset: said.offset ?? moment(new Date(said.local)).offset, time_from: "photo" }
      : source !== "camera" && file.lastModified && Date.now() - file.lastModified > 60000 ? { ...moment(new Date(file.lastModified)), time_from: "file" } : { ...moment(), time_from: "phone" };
    const { place, ...rest } = extra;
    const where = said.lat !== undefined ? { lat: said.lat, lon: said.lon, place_from: "photo" } : place && source === "camera" ? { ...place, place_from: "phone" } : {};
    if (await setting("places") === false) for (const k of ["lat", "lon", "accuracy", "place_from"]) delete where[k];
    const id = newId(), blob = new Blob([bytes], { type });
    const item = { id, state: "waiting", created: Date.now(), size: blob.size, tries: 0, sha, meta: { kind, name: file.name || "", mime: type, source, ...own, ...where, ...rest } };
    await tx(["items", "blobs", "kv"], "readwrite", (items, blobs, kv) => {
      blobs.put({ key: id + "/original", blob });
      if (sha) kv.put({ id }, "sha:" + sha);
      return done(items.put(item));
    });
    tell({ what: "added", id });
    if (kind === "photo") await copies(id, blob).catch(() => {});      // only after the original is safe
    return { id };
  }
  async function drawn(bitmap, longest, quality) {
    const scale = Math.min(1, longest / Math.max(bitmap.width, bitmap.height));
    const w = Math.max(1, Math.round(bitmap.width * scale)), h = Math.max(1, Math.round(bitmap.height * scale));
    if (self.OffscreenCanvas) {
      const canvas = new OffscreenCanvas(w, h);
      canvas.getContext("2d").drawImage(bitmap, 0, 0, w, h);
      return canvas.convertToBlob({ type: "image/jpeg", quality });
    }
    const canvas = Object.assign(document.createElement("canvas"), { width: w, height: h });
    canvas.getContext("2d").drawImage(bitmap, 0, 0, w, h);
    return new Promise((resolve) => canvas.toBlob(resolve, "image/jpeg", quality));
  }
  async function copies(id, blob) {
    const bitmap = await createImageBitmap(blob, { imageOrientation: "from-image" });
    const size = { width: bitmap.width, height: bitmap.height };
    const thumb = await drawn(bitmap, THUMB, .78);
    const ahead = blob.size > 1.4 * MB ? await drawn(bitmap, SEND_FIRST, .84) : null, aheadSum = ahead ? await sum(await ahead.arrayBuffer()) : "";
    bitmap.close?.();
    await tx(["items", "blobs"], "readwrite", async (items, blobs) => {
      const item = await done(items.get(id));
      if (!item) return;
      Object.assign(item, size);
      blobs.put({ key: id + "/thumb", blob: thumb });
      if (ahead && ahead.size < blob.size * .7 && item.state === "waiting" && !item.reducedSent) { blobs.put({ key: id + "/reduced", blob: ahead }); Object.assign(item, { reduced: ahead.size, reducedSum: aheadSum }); }
      await done(items.put(item));
    });
    tell({ what: "drawn", id });
  }
  async function addText(text, extra = {}) {
    const id = newId();
    const { place, ...rest } = extra;
    await tx(["items"], "readwrite", (items) => done(items.put({ id, state: "waiting", created: Date.now(), size: 0, tries: 0,
      meta: { kind: "text", source: "text", text, ...moment(), time_from: "phone", ...(place ? { ...place, place_from: "phone" } : {}), ...rest } })));
    tell({ what: "added", id });
    return { id };
  }

  // ---- a recording is kept second by second: closing the app in the middle loses at most the last one
  const recordings = {
    start: (rec, meta) => setting("rec:" + rec, { ...meta, started: Date.now() }),
    piece: (rec, blob) => tx(["pieces"], "readwrite", (s) => done(s.add({ rec, blob }))),
    async finish(rec, extra = {}) {
      const id = newId();
      const size = await tx(["pieces", "kv", "items", "blobs"], "readwrite", async (pieces, kv, items, blobs) => {
        const meta = await done(kv.get("rec:" + rec));
        const keys = await done(pieces.index("rec").getAllKeys(rec)), rows = await done(pieces.index("rec").getAll(rec));
        const type = meta?.mime || rows[0]?.blob.type || "audio/webm";
        const blob = new Blob(rows.map((r) => r.blob), { type: type.split(";")[0] });
        for (const key of keys) pieces.delete(key);
        kv.delete("rec:" + rec);
        if (!blob.size) return 0;
        const { place: _, seconds, peaks, started, mime, ...own } = { ...meta, ...extra }, place = extra.place || meta?.place;
        blobs.put({ key: id + "/original", blob });
        await done(items.put({ id, state: "waiting", created: Date.now(), size: blob.size, tries: 0,
          meta: { kind: "voice", source: "mic", name: "", ...moment(new Date(started || Date.now())), time_from: "phone", ...own, mime: blob.type, seconds: seconds || rows.length, peaks: peaks || [],
            ...(place ? { ...place, place_from: "phone" } : {}) } }));
        return blob.size;
      });
      if (!size) return null;
      tell({ what: "added", id });
      return { id };
    },
    drop: (rec) => tx(["pieces", "kv"], "readwrite", async (pieces, kv) => { for (const key of await done(pieces.index("rec").getAllKeys(rec))) pieces.delete(key); await done(kv.delete("rec:" + rec)); }),
    async rescue(except = "") {                                   // what was being recorded when the app went away
      const db = await open();
      const recs = new Set(await done(db.transaction("kv").objectStore("kv").getAllKeys(IDBKeyRange.bound("rec:", "rec:\uffff"))).then((keys) => keys.map((k) => k.slice(4))));
      const out = [];
      for (const rec of recs) if (rec !== except) { const made = await recordings.finish(rec); if (made) out.push(made); }
      return out;
    },
  };

  // ---- reading
  const all = () => tx(["items"], "readonly", (s) => done(s.getAll()));
  const blob = (id, part) => get("blobs", id + "/" + part).then((r) => r?.blob || null);
  async function pending() {
    const items = await all();
    const waiting = items.filter((i) => i.state !== "sent"), later = waiting.filter((i) => i.reducedSent && !i.problem);
    return { items: waiting.length - later.length, later: later.length, bytes: waiting.reduce((n, i) => n + (i.size || 0) - (i.done || 0), 0), problems: waiting.filter((i) => i.problem).length };
  }
  const edit = (id, fields) => change(id, (item) => { Object.assign(item.meta, fields); item.dirty = true; item.edits = (item.edits || 0) + 1; if (item.state === "sent") item.state = "waiting"; }).then((item) => { tell({ what: "changed", id }); return item; });
  const remove = (id) => tx(["items", "blobs"], "readwrite", async (items, blobs) => {
    for (const part of ["original", "reduced", "thumb"]) blobs.delete(id + "/" + part);
    await done(items.delete(id));
  }).then(() => tell({ what: "removed", id }));

  // ---- decisions and corrections: now if there is a network, in their order when it comes back if there is not
  async function act(path, method, body) {
    const waiting = await get("kv", "acts") || [];
    if (!waiting.length) try { return await call(method, path, JSON.stringify(body), "application/json", 90000); } catch (error) { if (error.status !== 0) throw error; }
    await tx(["kv"], "readwrite", async (kv) => { const list = await done(kv.get("acts")) || []; list.push({ path, method, body, at: Date.now() }); await done(kv.put(list, "acts")); });
    void wake();
    return { queued: true };
  }
  async function acts() {
    for (let list = await get("kv", "acts") || []; list.length; list = await get("kv", "acts") || []) {
      try { await call(list[0].method, list[0].path, JSON.stringify(list[0].body), "application/json", 90000); } catch (error) { if (error.status === 0 || error.status >= 500) throw error; }
      await tx(["kv"], "readwrite", async (kv) => { const left = await done(kv.get("acts")) || []; left.shift(); await done(kv.put(left, "acts")); });
    }
  }

  // ---- sending
  async function call(method, path, body, type, ms) {
    const stop = new AbortController(), clock = setTimeout(() => stop.abort(), ms);
    try {
      const response = await fetch(API + path, { method, body, signal: stop.signal, cache: "no-store", headers: { "X-Hoard-Request": "1", ...(type ? { "Content-Type": type } : {}) } });
      const data = await response.json().catch(() => null);
      if (response.ok && data?.ok) return data;
      const code = data?.detail?.code || data?.detail || data?.error || "";
      throw Object.assign(new Error(String(code || "HTTP " + response.status)), { status: response.ok ? 0 : response.status });
    } catch (error) {
      if (error.status === undefined) error.status = 0;           // no network, or the address does not answer
      throw error;
    } finally { clearTimeout(clock); }
  }
  let piece = FIRST_PIECE;
  async function upload(item, part, body, have) {
    let at = Math.min(have || 0, body.size), stuck = 0;
    for (;;) {
      const query = new URLSearchParams({ part, offset: at, size: body.size, sha: (part === "original" ? item.sha : item.reducedSum) || "", type: body.type, name: item.meta.name || "" });
      const from = Date.now(), end = Math.min(body.size, at + piece);
      let answer;
      try { answer = await call("PUT", `entries/${item.id}/media?${query}`, body.slice(at, end), "application/octet-stream", 60000); } catch (error) {
        if (error.status === 0 && piece > SMALLEST) piece = Math.max(SMALLEST, piece >> 1);         // a weak signal carries small pieces
        throw error;
      }
      const took = Date.now() - from;
      piece = Math.round(Math.max(SMALLEST, Math.min(LARGEST, piece * Math.max(.5, Math.min(2, 3500 / Math.max(took, 50))))));
      if (answer.complete) return;
      stuck = answer.have > at ? 0 : stuck + 1;
      if (stuck > 3 || answer.damaged && stuck > 1) throw Object.assign(new Error("damaged"), { status: 422 });
      at = answer.have;
      tell({ what: "sending", id: item.id, part, at, of: body.size });
    }
  }
  // Heavy originals wait for a wifi when the person says so and the browser can tell. The copy that goes ahead is enough for the page of the day.
  async function heavyNow() {
    const kind = self.navigator?.connection?.type;
    return (await setting("originals")) === "always" || !kind || !["cellular", "bluetooth", "wimax"].includes(kind);
  }
  async function sendOne(item, heavy) {
    const { id } = item;
    const small = item.reduced && !item.reducedSent;
    if (item.reducedSent && !heavy && !item.dirty) return false;
    const answer = await call("PUT", "entries/" + id, JSON.stringify(item.meta), "application/json", 30000);
    if (item.dirty) await change(id, (i) => { i.dirty = i.edits !== item.edits; });        // corrected again while this went out: that goes next
    if (answer.gone && !item.restore) { await finish(id, true); return true; }
    if (item.meta.kind !== "text" && answer.media !== "ready") {
      if (small && answer.media !== "reduced") {
        const body = await blob(id, "reduced");
        if (body) await upload(item, "reduced", body, answer.have.reduced);
      }
      if (small) await change(id, (i) => { i.reducedSent = true; i.done = 0; });
      if (small || item.reducedSent) { tell({ what: "ahead", id }); if (!heavy) return true; }
      const body = await blob(id, "original");
      if (!body) throw Object.assign(new Error("lost"), { status: 410 });
      await upload(item, "original", body, answer.have.original);
    }
    await finish(id);
    return true;
  }
  async function finish(id, gone = false) {
    await tx(["items", "blobs"], "readwrite", async (items, blobs) => {
      const item = await done(items.get(id));
      if (!item) return;
      const has = await done(blobs.getKey(id + "/original"));
      blobs.delete(id + "/reduced");
      if (gone) blobs.delete(id + "/original");
      if (item.dirty) { item.state = "waiting"; item.meta.text ??= ""; } else item.state = "sent";
      Object.assign(item, { problem: "", sent: Date.now(), kept: Boolean(has) && !gone });
      await done(items.put(item));
    });
    tell({ what: "sent", id });
  }
  // ---- what was sent: if the disk at home is put back from an older copy, what it lost goes again
  let reviewed = 0;
  async function review() {
    if (Date.now() - reviewed < REVIEW) return 0;
    const own = (await all()).filter((i) => i.state === "sent" && (i.kept || i.meta.kind === "text"));
    let lost = 0;
    for (let at = 0; at < own.length; at += 300) {
      const { missing } = await call("POST", "held", JSON.stringify({ ids: own.slice(at, at + 300).map((i) => i.id) }), "application/json", 30000);
      for (const id of missing) { lost += 1; await change(id, (i) => Object.assign(i, { state: "waiting", reduced: 0, reducedSent: false, done: 0 })); }
    }
    reviewed = Date.now();
    const { quota = 0, usage = 0 } = await self.navigator.storage?.estimate?.() || {};
    let room = quota && usage > quota / 2 ? 0 : KEEP_UP_TO;
    for (const item of (await all()).filter((i) => i.state === "sent" && i.kept).sort((a, b) => b.sent - a.sent)) {
      room -= item.size || 0;
      if (room < 0 || Date.now() - item.sent > KEEP_FOR) await release(item.id);
    }
    return lost;
  }
  const release = (id) => once(["items", "blobs"], "readwrite", async (items, blobs) => {
    const item = await done(items.get(id));
    if (!item || item.state !== "sent") return 0;
    blobs.delete(id + "/original");
    item.kept = false;
    await done(items.put(item));
    return item.size || 1;
  });
  // The browser gives back at once the room of what was never read, and of the rest only when the page opens again: hence the reserve.
  async function makeRoom() {
    let freed = await once(["blobs"], "readwrite", async (blobs) => { const there = await done(blobs.getKey("reserve")); blobs.delete("reserve"); return there ? RESERVE : 0; });
    for (const item of await once(["items"], "readonly", (s) => done(s.getAll()))) if (item.state === "sent" && item.kept) freed += await release(item.id);
    return freed;
  }
  const WEIGHT = { text: 0, voice: 1, photo: 2, video: 3 };
  let again = false;
  async function round() {
    let sent = 0;
    const heavy = await heavyNow();
    // words first, then recordings, then photos; a photo's copy ahead of any original
    const queue = (await all()).filter((i) => i.state === "waiting" && !(i.problem && Date.now() < (i.retry || 0)))
      .sort((a, b) => (WEIGHT[a.meta.kind] + (a.reducedSent ? 5 : 0)) - (WEIGHT[b.meta.kind] + (b.reducedSent ? 5 : 0)) || a.created - b.created);
    const passes = heavy ? [false, true] : [false];
    for (const originals of passes) for (const row of queue) {
      const item = await get("items", row.id);
      if (!item || item.state !== "waiting") continue;
      if (originals === false && heavy && item.reducedSent && !item.dirty) continue;                 // the first pass takes what is light
      try { if (await sendOne(item, originals || !item.reduced)) sent += 1; } catch (error) {
        if (error.status === 0 || error.status >= 500 || error.status === 408 || error.status === 429) return { sent, away: true };      // keep the order, try later
        await change(item.id, (i) => { i.tries += 1; i.problem = error.message; i.retry = Date.now() + Math.min(3600000, 60000 * 2 ** i.tries); });
        tell({ what: "problem", id: item.id });
      }
    }
    try { await acts(); } catch { return { sent, away: true }; }
    return { sent, away: false };
  }
  async function send() {
    const run = async () => {
      let out;
      do { again = false; out = await round(); if (!out.away && await review().catch(() => 0)) again = true; } while (again && !out.away);
      if (!out.away) await setting("up-to-date", Date.now());
      tell({ what: "done", ...out });
      return out;
    };
    if (!self.navigator?.locks) return run();
    return self.navigator.locks.request("hermes-cuaderno-send", { ifAvailable: true }, async (lock) => {
      if (!lock) { again = true; channel?.postMessage({ what: "again" }); return { sent: 0, busy: true }; }
      return run();
    });
  }
  channel?.addEventListener("message", (event) => { if (event.data?.what === "again") again = true; });
  // Ask the system to wake the worker when there is a network, also with the app closed.
  async function wake() {
    try {
      const registration = self.registration || await self.navigator.serviceWorker?.getRegistration("/cuaderno/");
      await registration?.sync?.register("cuaderno");
    } catch { /* not in this browser: it goes out when the app is open */ }
  }
  async function tidy() {                                          // what was sent long ago needs no copy here
    await once(["blobs"], "readwrite", async (blobs) => { if (!await done(blobs.getKey("reserve"))) blobs.put({ key: "reserve", blob: new Blob([new Uint8Array(RESERVE)]) }); }).catch(() => {});
    const old = (await all()).filter((i) => i.state === "sent" && Date.now() - (i.sent || 0) > 40 * 864e5);
    for (const item of old) await remove(item.id);
  }

  self.Cola = { act, addFile, addText, recordings, all, get: (id) => get("items", id), blob, pending, edit, remove, send, wake, tidy, setting, moment, dayOf, exif, typeOf, kindOf, wall, channel };
})(self);
