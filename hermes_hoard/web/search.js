import { node, rootLanguage } from "./module-actions.js";

const labels = {
  es: { title: "Buscar en Hermes", nav: "Buscar", back: "Volver a la búsqueda", loading: "Buscando…", functions: "Funciones",
    empty: "No hay resultados.", failed: "No se ha podido buscar. Vuelve a intentarlo.",
    products: "Productos", shipments: "Envíos y viajes", off: "desactivado", error: "no disponible",
    shipment: "Envío", trip: "Viaje", segment: "Tramo", target: "Producto", watcher: "Vigilante",
    count: (shown, total) => shown < total ? shown + " de " + total + " resultados" : total === 1 ? "1 resultado" : total + " resultados" },
  en: { title: "Search Hermes", nav: "Search", back: "Back to search", loading: "Searching…", functions: "Functions",
    empty: "No results.", failed: "Search failed. Try again.",
    products: "Products", shipments: "Shipments and trips", off: "turned off", error: "unavailable",
    shipment: "Shipment", trip: "Trip", segment: "Segment", target: "Product", watcher: "Watcher",
    count: (shown, total) => shown < total ? shown + " of " + total + " results" : total === 1 ? "1 result" : total + " results" },
};
const form = document.getElementById("hermes-search-form");
const bar = document.querySelector(".fusion-bar");
const storageKey = "hermes:last-search";

if (form) {
  const copy = labels[rootLanguage()];
  const input = document.getElementById("hermes-search-input");
  const status = document.getElementById("hermes-search-status");
  const results = document.getElementById("hermes-search-results");
  document.getElementById("search-title").textContent = copy.title;
  form.querySelector("button").textContent = copy.nav;
  let controller;
  let timer;

  async function search() {
    clearTimeout(timer);
    controller?.abort();
    const query = input.value.trim();
    try { sessionStorage.setItem(storageKey, query); } catch { /* The query still works in this view. */ }
    if (!query) {
      status.textContent = "";
      results.replaceChildren();
      return;
    }
    const job = new AbortController();
    controller = job;
    status.textContent = copy.loading;
    try {
      const response = await fetch("/api/search?" + new URLSearchParams({ query }), { signal: job.signal });
      if (!response.ok) throw new Error();
      const data = await response.json();
      if (job.signal.aborted) return;
      const summary = data.count ? copy.count(data.items.length, data.count) : copy.empty;
      const unavailable = Object.entries(data.modules).filter(([, state]) => state !== "ready");
      const availability = unavailable.map(([key, state]) => copy[key] + " · " + copy[state]);
      status.textContent = [summary, ...availability].join("  |  ");
      results.replaceChildren(...data.items.map((row) => {
        const li = node("li");
        const link = node("a", "", { href: row.url + "&return=search" });
        link.append(node("strong", row.title || copy[row.kind]), node("span", copy[row.kind]));
        li.append(link);
        return li;
      }));
    } catch (error) {
      if (error.name === "AbortError") return;
      status.textContent = copy.failed;
      results.replaceChildren();
    }
  }

  form.onsubmit = (event) => {
    event.preventDefault();
    void search();
  };
  input.addEventListener("input", () => {
    clearTimeout(timer);
    controller?.abort();
    timer = setTimeout(search, 180);
  });
  document.addEventListener("hermes-modules-changed", () => { if (input.value.trim()) void search(); });
  function restore() {
    if (location.hash !== "#search") return;
    if (!input.value) {
      try { input.value = sessionStorage.getItem(storageKey) || ""; } catch { /* Use the visible query. */ }
    }
    input.focus({ preventScroll: true });
    if (input.value) void search();
  }
  window.addEventListener("hashchange", restore);
  restore();
}
if (bar) {
  const link = node("a", "", { href: "/#search" });
  bar.append(link);
  function update() {
    const copy = labels[document.documentElement.lang] || labels.es;
    const search = new URLSearchParams(location.hash.split("?")[1] || "");
    link.textContent = search.get("return") === "search" ? copy.back : copy.nav;
    bar.querySelector(".fusion-functions").textContent = copy.functions;
  }
  new MutationObserver(update).observe(document.documentElement, { attributeFilter: ["lang"] });
  window.addEventListener("hashchange", update);
  update();
}
