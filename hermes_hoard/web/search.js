import { node, rootLanguage } from "./module-actions.js";
import { mountRecentResults } from "./recent-results.js";
import { mountSavedSearches } from "./saved-searches.js";

const labels = {
  es: { title: "Buscar en Hermes", nav: "Buscar", back: "Volver a la búsqueda", loading: "Buscando…", functions: "Funciones",
    empty: "No hay resultados.", failed: "No se ha podido buscar. Vuelve a intentarlo.",
    products: "Productos", shipments: "Envíos y viajes", off: "desactivado", error: "no disponible",
    shipment: "Envío", trip: "Viaje", segment: "Tramo", target: "Producto", watcher: "Vigilante",
    filters: "Tipo de resultado", types: { "": "Todos", shipment: "Envíos", trip: "Viajes", segment: "Tramos", watcher: "Vigilantes", target: "Productos" },
    states: { in_transit: "En tránsito", out_for_delivery: "En reparto", available_for_pickup: "Listo para recoger", delivered: "Entregado",
      availability: "Disponibilidad", secondhand: "Segunda mano", information: "Información", IN_STOCK: "En stock", PREORDER: "Preventa", OUT_OF_STOCK: "Agotado" },
    count: (shown, total) => shown < total ? shown + " de " + total + " resultados" : total === 1 ? "1 resultado" : total + " resultados" },
  en: { title: "Search Hermes", nav: "Search", back: "Back to search", loading: "Searching…", functions: "Functions",
    empty: "No results.", failed: "Search failed. Try again.",
    products: "Products", shipments: "Shipments and trips", off: "turned off", error: "unavailable",
    shipment: "Shipment", trip: "Trip", segment: "Segment", target: "Product", watcher: "Watcher",
    filters: "Result type", types: { "": "All", shipment: "Shipments", trip: "Trips", segment: "Segments", watcher: "Watchers", target: "Products" },
    states: { in_transit: "In transit", out_for_delivery: "Out for delivery", available_for_pickup: "Ready for pickup", delivered: "Delivered",
      availability: "Availability", secondhand: "Second-hand", information: "Information", IN_STOCK: "In stock", PREORDER: "Pre-order", OUT_OF_STOCK: "Sold out" },
    count: (shown, total) => shown < total ? shown + " of " + total + " results" : total === 1 ? "1 result" : total + " results" },
};
const form = document.getElementById("hermes-search-form");
const bar = document.querySelector(".fusion-bar");
const storageKey = "hermes:last-search";
const kindKey = "hermes:last-search-kind";

if (form) {
  const language = rootLanguage();
  const copy = labels[language];
  const locale = language === "en" ? "en-GB" : "es-ES";
  const day = new Intl.DateTimeFormat(locale, { day: "numeric", month: "short", year: "numeric" });
  const input = document.getElementById("hermes-search-input");
  const status = document.getElementById("hermes-search-status");
  const results = document.getElementById("hermes-search-results");
  const filters = document.getElementById("hermes-search-filters");
  filters.setAttribute("aria-label", copy.filters);
  input.setAttribute("aria-keyshortcuts", "Control+K Meta+K");
  document.getElementById("search-title").textContent = copy.title;
  form.querySelector("button").textContent = copy.nav;
  let controller;
  let timer;
  let displayed = "";
  let kind = "";
  try { kind = sessionStorage.getItem(kindKey) || ""; } catch { /* Start with all kinds. */ }
  if (!Object.hasOwn(copy.types, kind)) kind = "";
  const setSavedSearch = mountSavedSearches(language, copy.types, (entry) => {
    input.value = entry.query;
    kind = Object.hasOwn(copy.types, entry.kind) ? entry.kind : "";
    void search();
  });
  const recent = mountRecentResults(language, copy, input);
  const resultLinks = () => [...results.querySelectorAll("a")];
  const buttons = Object.entries(copy.types).map(([type, label]) => {
    const button = node("button", label, { type: "button", className: "secondary" });
    button.onclick = () => {
      kind = type;
      void search();
    };
    filters.append(button);
    return { type, label, button };
  });

  function showFilters(counts) {
    const total = Object.values(counts).reduce((sum, count) => sum + count, 0);
    filters.hidden = !total && !kind;
    for (const { type, label, button } of buttons) {
      const count = type ? counts[type] || 0 : total;
      button.textContent = label + " (" + count + ")";
      button.hidden = !!type && !count && type !== kind;
      button.setAttribute("aria-pressed", String(type === kind));
    }
  }

  function preview(row) {
    const info = row.preview || {};
    const parts = [copy[row.kind], info.context, copy.states[info.status]];
    if (info.date) {
      const date = new Date(info.date.slice(0, 10) + "T12:00:00");
      if (!Number.isNaN(date.valueOf())) parts.push(day.format(date));
    }
    if (Number.isFinite(info.price) && info.currency) {
      try { parts.push(new Intl.NumberFormat(locale, { style: "currency", currency: info.currency }).format(info.price)); }
      catch { parts.push(String(info.price) + " " + info.currency); }
    }
    return parts.filter(Boolean).join(" · ");
  }

  async function search() {
    clearTimeout(timer);
    controller?.abort();
    displayed = "";
    const query = input.value.trim();
    setSavedSearch(query, kind);
    try {
      sessionStorage.setItem(storageKey, query);
      sessionStorage.setItem(kindKey, kind);
    } catch { /* The query still works in this view. */ }
    if (!query) {
      status.textContent = "";
      filters.hidden = true;
      results.replaceChildren();
      return;
    }
    const job = new AbortController();
    controller = job;
    status.textContent = copy.loading;
    try {
      const response = await fetch("/api/search?" + new URLSearchParams({ query, kind }), { signal: job.signal });
      if (!response.ok) throw new Error();
      const data = await response.json();
      if (job.signal.aborted) return;
      if (data.direct && kind) {
        kind = "";
        setSavedSearch(query, kind);
        try { sessionStorage.setItem(kindKey, kind); } catch { /* The exact result is still available. */ }
      }
      showFilters(data.counts);
      const summary = data.count ? copy.count(data.items.length, data.count) : copy.empty;
      const unavailable = Object.entries(data.modules).filter(([, state]) => state !== "ready");
      const availability = unavailable.map(([key, state]) => copy[key] + " · " + copy[state]);
      status.textContent = [summary, ...availability].join("  |  ");
      results.replaceChildren(...data.items.map((row) => {
        const li = node("li");
        const url = row.url + "&return=search";
        const link = node("a", "", { href: url });
        link.append(node("strong", row.title || copy[row.kind]), node("span", preview(row)));
        link.addEventListener("click", () => recent.remember(row, url));
        link.addEventListener("auxclick", (event) => {
          if (event.button === 1) recent.remember(row, url);
        });
        li.append(link);
        return li;
      }));
      displayed = query;
    } catch (error) {
      if (error.name === "AbortError") return;
      displayed = "";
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
    displayed = "";
    setSavedSearch(input.value.trim(), kind);
    timer = setTimeout(search, 180);
  });
  input.addEventListener("keydown", (event) => {
    if (event.isComposing || displayed !== input.value.trim()) return;
    const links = input.value.trim() ? resultLinks() : recent.links();
    if (!links.length) return;
    if (event.key === "ArrowDown" || event.key === "ArrowUp") {
      event.preventDefault();
      links[event.key === "ArrowDown" ? 0 : links.length - 1].focus();
    } else if (event.key === "Enter") {
      event.preventDefault();
      links[0].click();
    }
  });
  document.getElementById("search").addEventListener("keydown", (event) => {
    const links = results.contains(event.target) ? resultLinks() : recent.links();
    const index = links.indexOf(event.target);
    if (index < 0 || !["ArrowDown", "ArrowUp", "Escape"].includes(event.key)) return;
    event.preventDefault();
    if (event.key === "Escape") input.focus();
    else (links[index + (event.key === "ArrowDown" ? 1 : -1)] || input).focus();
  });
  document.addEventListener("hermes-modules-changed", () => { if (input.value.trim()) void search(); });
  function restore() {
    if (location.hash !== "#search") return;
    if (!input.value) {
      try { input.value = sessionStorage.getItem(storageKey) || ""; } catch { /* Use the visible query. */ }
    }
    if (input.value) void search();
  }
  window.addEventListener("hashchange", () => {
    restore();
    if (location.hash === "#search") input.focus({ preventScroll: true });
  });
  window.addEventListener("load", () => {
    // The browser can reset focus while it scrolls to the initial fragment.
    requestAnimationFrame(() => {
      if (location.hash === "#search" && document.activeElement === document.body) input.focus({ preventScroll: true });
    });
  }, { once: true });
  restore();
}
if (bar) {
  const link = node("a", "", { href: "/#search" });
  link.setAttribute("aria-keyshortcuts", "Control+K Meta+K");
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
if (form || bar) {
  document.addEventListener("keydown", (event) => {
    if (event.isComposing || event.altKey || !(event.ctrlKey || event.metaKey) || event.key.toLowerCase() !== "k") return;
    event.preventDefault();
    if (form) {
      if (location.hash !== "#search") location.hash = "search";
      document.getElementById("hermes-search-input").focus();
    } else {
      location.assign("/#search");
    }
  });
}
