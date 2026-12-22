// The notebook without a network, and sending with the app closed. The page opens from this phone at once; a new build is
// fetched behind and used the next time.
importScripts("/static/cuaderno/cola.js");
const SHELL = "cuaderno-__MARK__", DATA = "cuaderno-datos-1", IMAGES = "cuaderno-fotos-1";
const PATIENCE_MS = 2500, IMAGES_KEPT = 900;

// Everything the page needs to open, from what is already here and the rest from home.
async function fill() {
  const cache = await caches.open(SHELL), kept = await cache.match("/cuaderno/");
  let html = kept && await kept.text();
  if (!html) {
    const response = await fetch("/cuaderno/", { cache: "no-cache" });
    if (!response.ok) throw new Error("shell");
    await cache.put("/cuaderno/", response.clone());
    html = await response.text();
  }
  const parts = [...html.matchAll(/(?:src|href)="(\/[^"#?]+\.(?:js|css|png|ico|woff2|webmanifest))"/g)].map((m) => m[1]);
  const needed = [...new Set([...parts, "/api/family/fonts/radio-canada.woff2", "/api/family/fonts/literata.woff2", "/static/module-actions.js"])], lost = [];
  await Promise.all(needed.map(async (part) => { if (!await cache.match(part)) await cache.add(part).catch(() => { if (part.includes("/cuaderno/")) lost.push(part); }); }));
  if (lost.length) throw new Error("missing " + lost.join());                                 // half a page is worse than the old one
}
self.addEventListener("install", (event) => { event.waitUntil(fill().then(() => self.skipWaiting())); });
// Each time the page opens it asks for this: if the phone or something else emptied part of it, it is filled again.
self.addEventListener("message", (event) => { if (event.data === "fill") event.waitUntil(fill().catch(() => {})); });
self.addEventListener("activate", (event) => {
  event.waitUntil((async () => {
    for (const name of await caches.keys()) if (name.startsWith("cuaderno-") && ![SHELL, DATA, IMAGES].includes(name)) await caches.delete(name);
    await self.clients.claim();
  })());
});

const away = () => new Response(JSON.stringify({ ok: false, error: "offline" }), { status: 503, headers: { "Content-Type": "application/json" } });
async function fresh(request, key) {
  const cache = await caches.open(DATA);
  const asked = fetch(request).then(async (response) => {
    if (response.ok) {
      const headers = new Headers(response.headers);
      for (const name of ["content-encoding", "content-length", "transfer-encoding"]) headers.delete(name);
      headers.set("X-Kept", String(Date.now()));
      await cache.put(key, new Response(await response.clone().blob(), { headers }));
    }
    return response;
  });
  const kept = await cache.match(key);
  if (!kept) return asked.catch(away);
  try {
    const first = await Promise.race([asked, new Promise((resolve) => setTimeout(resolve, PATIENCE_MS, "late"))]);
    if (first !== "late" && first.status < 500) return first;
    asked.catch(() => {});
  } catch { /* no network */ }
  return kept;
}
async function picture(request) {
  const cache = await caches.open(IMAGES), kept = await cache.match(request);
  if (kept) return kept;
  try {
    const response = await fetch(request);
    if (response.ok && response.status === 200) {
      await cache.put(request, response.clone());
      if (Math.random() < .03) { const keys = await cache.keys(); for (const old of keys.slice(0, Math.max(0, keys.length - IMAGES_KEPT))) await cache.delete(old); }
    }
    return response;
  } catch { return Response.error(); }
}

// What the phone's gallery (or any app) shares comes here as a form. It is kept before answering, with or without a network.
async function shared(request) {
  const counts = { nuevo: 0, repetido: 0, no: 0 };
  try {
    const form = await request.formData();
    const files = form.getAll("files").filter((f) => typeof f !== "string" && f.size);
    for (const file of files) {
      try { counts[(await Cola.addFile(file, "share")).again ? "repetido" : "nuevo"] += 1; } catch { counts.no += 1; }
    }
    const words = [form.get("title"), form.get("text"), form.get("url")].filter((t) => typeof t === "string" && t.trim());
    const text = [...new Set(words.map((t) => t.trim()))].filter((t, i, all) => !all.some((o, j) => j !== i && o.includes(t))).join("\n");
    if (text && !files.length) { await Cola.addText(text, { source: "share" }); counts.nuevo += 1; }
  } catch { counts.no += 1; }
  await Cola.wake();
  return Response.redirect("/cuaderno/?" + new URLSearchParams({ compartido: counts.nuevo, repetido: counts.repetido, fallo: counts.no }), 303);
}

self.addEventListener("fetch", (event) => {
  const { request } = event, url = new URL(request.url);
  if (url.origin !== self.location.origin) return;
  const path = url.pathname;
  if (request.method === "POST" && path === "/cuaderno/compartir") { event.respondWith(shared(request)); return; }
  if (request.method !== "GET") return;
  if (request.mode === "navigate" && (path === "/cuaderno/" || path === "/cuaderno")) {
    event.respondWith((async () => (await (await caches.open(SHELL)).match("/cuaderno/")) || fetch(request))());
    return;
  }
  if (/^\/api\/journal\/entries\/[^/]+\/image$/.test(path)) { event.respondWith(picture(request)); return; }
  if (/^\/api\/journal\/(state|days\/)/.test(path)) { event.respondWith(fresh(request, path + url.search)); return; }
  if (/^\/api\/family\/\w+\.js$/.test(path)) { event.respondWith(fetch(request).then(async (r) => { if (r.ok) (await caches.open(SHELL)).put(request, r.clone()); return r; }).catch(async () => (await caches.match(request)) || Response.error())); return; }
  if (/^\/(static\/|api\/family\/fonts\/)/.test(path) || path === "/cuaderno/manifest.webmanifest") {
    event.respondWith((async () => {
      const kept = await caches.match(request, { ignoreSearch: false });
      if (kept) return kept;
      const response = await fetch(request);
      if (response.ok && path.startsWith("/static/v-")) (await caches.open(SHELL)).put(request, response.clone());
      return response;
    })());
  }
});

// The system wakes the worker when there is a network. Throwing asks it to try again later.
const send = async () => { const out = await Cola.send(); if (out.away) throw new Error("still away"); };
self.addEventListener("sync", (event) => { if (event.tag === "cuaderno") event.waitUntil(send()); });
self.addEventListener("periodicsync", (event) => { if (event.tag === "cuaderno") event.waitUntil(send().catch(() => {})); });
self.addEventListener("message", (event) => { if (event.data === "send") event.waitUntil(Cola.send()); });
