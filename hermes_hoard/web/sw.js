// Hermes offline. The shell comes from this build's cache; data comes from the network and, when it does not answer, from the
// last answer kept here. Nothing is written while offline: the pages queue their own actions (outbox.js).
const MARK = __MARK__;
const READS = new Set(__READS__);
const SHELL = "hermes-shell-" + MARK;
const DATA = "hermes-data-1";
const FILES = "hermes-files-1";
const PATIENCE_MS = 3500;          // a network slower than this and an answer already kept: show the kept one
const KEPT = 400;                  // answers kept at most; the oldest go first

// A file of the shell and, for a script, the ones it imports: the page names only the first.
async function take(cache, path) {
  if (await cache.match(path)) return;
  const response = await fetch(path);
  if (!response.ok) return;
  await cache.put(path, response.clone());
  if (!path.endsWith(".js") || path.includes("/assets/")) return;
  const next = [...(await response.text()).matchAll(/(?:from|import)\s*\(?\s*"(\.\/[^"]+\.js)"/g)].map((m) => new URL(m[1], new URL(path, location.origin)).pathname);
  await Promise.allSettled(next.map((part) => take(cache, part)));
}

self.addEventListener("install", (event) => {
  event.waitUntil((async () => {
    const cache = await caches.open(SHELL);
    await Promise.allSettled(["/", "/shipments/", "/products/"].map(async (page) => {
      const response = await fetch(page, { cache: "no-cache" });
      if (!response.ok || response.redirected) return;
      await cache.put(page, response.clone());
      const html = await response.text();
      const parts = [...html.matchAll(/(?:src|href)="(\/[^"#?]+\.(?:js|css|png|ico|woff2))"/g)].map((m) => m[1]);
      await Promise.allSettled([...new Set(parts)].map((part) => take(cache, part)));
    }));
    // what the first screen of each part shows, for whoever loses the network before opening it a second time
    await Promise.allSettled(["/api/modules", "/api/today/shipments", "/api/today/travel", "/api/today/products", "/shipments/api/dashboard", "/products/api/dashboard"].map(async (path) => {
      const response = await fetch(path);
      if (response.ok) await keep(DATA, path, response);
    }));
    await self.skipWaiting();
  })());
});

self.addEventListener("activate", (event) => {
  event.waitUntil((async () => {
    const names = await caches.keys();
    // the notebook is another app of this address, with its own worker: what it keeps is not touched
    await Promise.all(names.filter((n) => ![SHELL, DATA, FILES].includes(n) && !n.startsWith("cuaderno-")).map((n) => caches.delete(n)));
    await self.clients.claim();
  })());
});

const offline = () => new Response(JSON.stringify({ error: "offline", code: "network" }), { status: 503, headers: { "Content-Type": "application/json" } });

async function keep(name, key, response) {
  const cache = await caches.open(name);
  const headers = new Headers(response.headers);
  for (const name of ["content-encoding", "content-length", "transfer-encoding"]) headers.delete(name);     // the kept body is already open
  headers.set("X-Hermes-Kept", String(Date.now()));
  await cache.put(key, new Response(await response.blob(), { status: response.status, headers }));
  if (name === DATA && Math.random() < 0.05) {
    const keys = await cache.keys();
    await Promise.all(keys.slice(0, Math.max(0, keys.length - KEPT)).map((k) => cache.delete(k)));
  }
}

// Network first; the kept answer when it fails, or when it takes too long and there is one.
async function fresh(request, name, key) {
  const cache = await caches.open(name);
  const asked = fetch(request).then(async (response) => {
    if (response.ok && !response.redirected) await keep(name, key, response.clone());
    return response;
  });
  const kept = await cache.match(key);
  if (!kept) return asked.catch(() => request.mode === "navigate" ? caches.match("/").then((r) => r || Response.error()) : offline());
  const late = new Promise((resolve) => setTimeout(resolve, PATIENCE_MS, "late"));
  try {
    const first = await Promise.race([asked, late]);
    if (first !== "late" && first.status < 500) return first;
    asked.catch(() => {});
    return kept;
  } catch {
    return kept;
  }
}

self.addEventListener("fetch", (event) => {
  const { request } = event;
  const url = new URL(request.url);
  if (url.origin !== self.location.origin) return;
  const path = url.pathname;
  if (request.method === "GET" && /^\/shipments\/api\/trip-files\//.test(path)) {      // a boarding pass never changes
    event.respondWith((async () => {
      const cache = await caches.open(FILES);
      const kept = await cache.match(path);
      if (kept) return kept;
      try {
        const response = await fetch(request);
        if (response.ok) cache.put(path, response.clone());
        return response;
      } catch { return offline(); }
    })());
    return;
  }
  if (request.mode === "navigate") {
    if (request.method !== "GET" || path.includes("/api/")) return;
    event.respondWith(fresh(request, SHELL, path));
    return;
  }
  if (request.method === "GET" && (path.startsWith("/static/") || /^\/(shipments|products)\/(assets\/|[\w.-]+\.(png|ico|svg)$)/.test(path) || /\/(launcher|proposals|gestures|related|known)\.js$|\/family\/(theme\.css|fonts\/)/.test(path))) {
    event.respondWith((async () => {
      const cache = await caches.open(SHELL);
      const kept = await cache.match(request);
      if (kept) return kept;
      const response = await fetch(request);
      if (response.ok) cache.put(request, response.clone());
      return response;
    })());
    return;
  }
  if (request.method === "GET" && /^(\/(shipments|products))?\/api\//.test(path)) {
    if (/\/(events\/live|live|copilot|agent)\b/.test(path) || (request.headers.get("accept") || "").includes("event-stream")) return;
    event.respondWith(fresh(request, DATA, path + url.search));
    return;
  }
  if (request.method === "POST" && path.endsWith("/api/ui/call")) {
    event.respondWith((async () => {
      const body = await request.clone().text();
      let name = "";
      try { name = JSON.parse(body).name; } catch { /* not ours to keep */ }
      if (!READS.has(name)) return fetch(request).catch(offline);
      return fresh(request, DATA, path + "?read=" + encodeURIComponent(body));
    })());
  }
});
