import { node, request, rootLanguage } from "./module-actions.js";

const lang = rootLanguage();
const copy = {
  es: { title: "Historial de recepciones", back: "Volver a Hoy", label: "Buscar por pedido, envío o artículo",
    search: "Buscar", clear: "Ver todas", loading: "Cargando recepciones…", off: "El módulo de Envíos está desactivado.",
    empty: "Todavía no hay recepciones registradas.", unmatched: "No hay recepciones que coincidan con la búsqueda.",
    error: "No se ha podido cargar el historial.", retry: "Reintentar", adjusted: "Cantidades ajustadas",
    shipment: "Envío", previous: "Anterior", next: "Siguiente", range: (first, last, total) => first + "–" + last + " de " + total },
  en: { title: "Receipt history", back: "Back to Today", label: "Search by order, shipment or item",
    search: "Search", clear: "See all", loading: "Loading receipts…", off: "The Shipments module is off.",
    empty: "No receipts have been recorded yet.", unmatched: "No receipts match your search.",
    error: "Could not load receipt history.", retry: "Retry", adjusted: "Quantities adjusted",
    shipment: "Shipment", previous: "Previous", next: "Next", range: (first, last, total) => first + "–" + last + " of " + total },
};
const t = copy[lang];
const locale = lang === "en" ? "en-GB" : "es-ES";
const date = new Intl.DateTimeFormat(locale, { dateStyle: "medium", timeStyle: "short" });
const quantity = new Intl.NumberFormat(locale, { maximumFractionDigits: 12 });
const panel = document.getElementById("receipt-history");
const title = document.getElementById("receipt-history-title");
const form = document.getElementById("receipt-history-search");
const input = form.elements.query;
const clear = document.getElementById("receipt-history-clear");
const content = document.getElementById("receipt-history-items");
const pageSize = 12;

title.textContent = t.title;
document.getElementById("receipt-history-back").textContent = t.back;
document.getElementById("receipt-history-label").textContent = t.label;
form.querySelector("button").textContent = t.search;
clear.textContent = t.clear;

function address(query = "", page = 1) {
  const params = new URLSearchParams();
  if (query) params.set("q", query);
  if (page > 1) params.set("page", page);
  return "#receipt-history" + (params.size ? "?" + params : "");
}

function entry(row) {
  const li = node("li");
  const link = node("a", "", { href: row.url });
  const timestamp = new Date(row.received_at);
  link.append(node("strong", row.title || t.shipment));
  if (row.order_ref && row.order_ref !== row.title) link.append(node("span", row.order_ref));
  link.append(node("time", date.format(timestamp), { dateTime: row.received_at }));
  for (const line of row.lines) {
    link.append(node("span", line.title + " · " + quantity.format(line.quantity) + " " + line.unit));
  }
  if (row.adjusted) link.append(node("span", t.adjusted));
  li.append(link);
  return li;
}

let version = 0;
async function load(focus = false) {
  const ticket = ++version;
  const [hash, search] = location.hash.split("?");
  panel.hidden = hash !== "#receipt-history";
  if (panel.hidden) return;
  if (focus) {
    title.focus({ preventScroll: true });
    panel.scrollIntoView();
  }
  const params = new URLSearchParams(search);
  const query = params.get("q") || "";
  const page = Math.max(1, parseInt(params.get("page"), 10) || 1);
  input.value = query;
  clear.hidden = !query;
  const status = node("p", t.loading);
  status.setAttribute("role", "status");
  content.replaceChildren(status);
  try {
    const result = await request("/api/receipts/history?" + new URLSearchParams({ query, offset: (page - 1) * pageSize, limit: pageSize }));
    if (ticket !== version) return;
    if (result.state === "error") throw new Error();
    if (result.state === "off") {
      status.textContent = t.off;
      return;
    }
    if (!result.items.length) {
      if (page > 1 && result.count) location.replace(address(query, Math.ceil(result.count / pageSize)));
      else status.textContent = query ? t.unmatched : t.empty;
      return;
    }
    const list = node("ul", "", { className: "today-list receipt-history-list" });
    list.append(...result.items.map(entry));
    content.replaceChildren(list);
    if (result.count <= result.limit) return;
    const pager = node("div", "", { className: "receipt-pager" });
    if (page > 1) pager.append(node("a", t.previous, { href: address(query, page - 1), className: "today-more" }));
    pager.append(node("span", t.range(result.offset + 1, result.offset + result.items.length, result.count)));
    if (result.offset + result.items.length < result.count) {
      pager.append(node("a", t.next, { href: address(query, page + 1), className: "today-more" }));
    }
    content.append(pager);
  } catch {
    if (ticket !== version) return;
    status.textContent = t.error;
    const retry = node("button", t.retry, { type: "button", className: "secondary" });
    retry.onclick = () => void load();
    content.append(retry);
  }
}

form.onsubmit = (event) => {
  event.preventDefault();
  const url = address(input.value.trim());
  if (location.hash === url) void load();
  else location.hash = url;
};
window.addEventListener("hashchange", () => void load(true));
window.addEventListener("pageshow", (event) => { if (event.persisted) void load(); });
document.addEventListener("hermes-modules-changed", () => void load());
void load();
window.addEventListener("load", () => {
  requestAnimationFrame(() => { if (!panel.hidden) panel.scrollIntoView(); });
}, { once: true });
