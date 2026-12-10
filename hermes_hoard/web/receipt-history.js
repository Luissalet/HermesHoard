import { node, request, rootLanguage } from "./module-actions.js";

const lang = rootLanguage();
const copy = {
  es: { title: "Historial de recepciones", back: "Volver a Hoy", label: "Buscar por pedido, envío, artículo o seguimiento",
    scope: "Recepciones de este paquete", removeScope: "Quitar filtro de paquete", backPackage: "Volver al paquete",
    emptyPackage: "Este paquete aún no tiene recepciones.", filters: "Filtrar recepciones", all: "Todas", open: "Por resolver", confirmed: "Con confirmación",
    search: "Buscar", clear: "Borrar búsqueda", loading: "Cargando recepciones…", off: "El módulo de Envíos está desactivado.",
    empty: "Todavía no hay recepciones registradas.", noOpen: "No hay envíos a la familia por resolver.",
    noConfirmed: "Aún no hay envíos a la familia confirmados.", unmatched: "No hay recepciones que coincidan con la búsqueda.",
    error: "No se ha podido cargar el historial.", retry: "Reintentar", adjusted: "Cantidades ajustadas",
    pending: "En curso", failed: "Con error",
    unconfirmed: "Sin confirmar", check: "Consultar de nuevo", transferError: "No se ha podido consultar el envío.",
    openOrder: "Abrir pedido de origen", openPackage: "Abrir paquete", tracking: "Seguimiento", destinations: { homehoard: "Inventario", cookhoard: "Despensa", ledger: "Conciliación" },
    openDestination: { homehoard: "Abrir en inventario", cookhoard: "Abrir en despensa", ledger: "Abrir conciliación" },
    shipment: "Envío", previous: "Anterior", next: "Siguiente", range: (first, last, total) => first + "–" + last + " de " + total },
  en: { title: "Receipt history", back: "Back to Today", label: "Search by order, shipment, item or tracking number",
    scope: "Receipts in this package", removeScope: "Clear package filter", backPackage: "Back to package",
    emptyPackage: "This package has no receipts yet.", filters: "Filter receipts", all: "All", open: "Needs attention", confirmed: "With confirmation",
    search: "Search", clear: "Clear search", loading: "Loading receipts…", off: "The Shipments module is off.",
    empty: "No receipts have been recorded yet.", noOpen: "No family transfers need attention.",
    noConfirmed: "No family transfers have been confirmed yet.", unmatched: "No receipts match your search.",
    error: "Could not load receipt history.", retry: "Retry", adjusted: "Quantities adjusted",
    pending: "In progress", failed: "Failed",
    unconfirmed: "Unconfirmed", check: "Check again", transferError: "Could not check the transfer.",
    openOrder: "Open original order", openPackage: "Open package", tracking: "Tracking", destinations: { homehoard: "Inventory", cookhoard: "Pantry", ledger: "Reconciliation" },
    openDestination: { homehoard: "Open in inventory", cookhoard: "Open in pantry", ledger: "Open reconciliation" },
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
const filters = document.getElementById("receipt-history-filters");
const packageFilter = document.getElementById("receipt-history-package");
const back = document.getElementById("receipt-history-back");
const content = document.getElementById("receipt-history-items");
const views = ["all", "open", "confirmed"];
const pageSize = 12;

title.textContent = t.title;
packageFilter.querySelector("span").textContent = t.scope;
const clearPackage = packageFilter.querySelector("a");
clearPackage.textContent = t.removeScope;
document.getElementById("receipt-history-label").textContent = t.label;
form.querySelector("button").textContent = t.search;
clear.textContent = t.clear;
filters.setAttribute("aria-label", t.filters);

function address({ query = "", view = "all", page = 1, shipment = "", receipt = "", packageId = "" } = {}) {
  const params = new URLSearchParams();
  if (query) params.set("q", query);
  if (view !== "all") params.set("view", view);
  if (page > 1) params.set("page", page);
  if (packageId) params.set("package", packageId);
  if (receipt) {
    if (shipment) params.set("shipment", shipment);
    params.set("receipt", receipt);
  }
  return "#receipt-history" + (params.size ? "?" + params : "");
}

const familyEndpoint = "/shipments/api/family";
let family;
let linkHandle;

function showFamilyLinks(list) {
  family ??= import(familyEndpoint + "/uri-links.js").catch(() => {
    family = undefined;
    return null;
  });
  void family.then((library) => {
    if (!library || !list.isConnected) return;
    linkHandle = library.enhance(list, { lang, endpoint: familyEndpoint + "/open", describe: false });
  });
}

function familyAddress({ uri, locator }) {
  return uri + (locator ? "#" + encodeURIComponent(locator) : "");
}

function transferItem(row, transfer) {
  const name = t.destinations[transfer.app] || transfer.app;
  if (transfer.status === "done" && transfer.result?.uri) {
    return node("a", t.openDestination[transfer.app] || name, { href: familyAddress(transfer.result) });
  }
  const action = node("div", "", { className: "receipt-history-transfer" });
  const button = node("button", t.check, { type: "button", className: "secondary" });
  button.setAttribute("aria-label", t.check + " · " + name);
  const status = node("span", name + " · " + (t[transfer.status] || t.unconfirmed));
  status.setAttribute("role", "status");
  action.append(status, button);
  button.onclick = async () => {
    button.disabled = true;
    try {
      const answer = await request("/api/shipment-transfers", "POST", { shipment: row.shipment, request_id: transfer.request_id });
      if (answer.code === "destination_unavailable") throw new Error();
      if (action.isConnected) await load();
    } catch {
      status.textContent = t.transferError;
    } finally {
      button.disabled = false;
    }
  };
  return action;
}

function entry(row, origin) {
  const li = node("li");
  const link = node("a", "", { href: row.url + "&" + origin });
  const timestamp = new Date(row.received_at);
  link.append(node("strong", row.title || t.shipment));
  if (row.order_ref && row.order_ref !== row.title) link.append(node("span", row.order_ref));
  link.append(node("time", date.format(timestamp), { dateTime: row.received_at }));
  for (const line of row.lines) {
    link.append(node("span", line.title + " · " + quantity.format(line.quantity) + " " + line.unit));
  }
  if (!row.package?.tracking_number && row.tracking_number) {
    link.append(node("span", t.tracking + " · " + row.tracking_number));
  }
  if (row.adjusted) link.append(node("span", t.adjusted));
  li.append(link);
  if (row.package || row.order_origin?.uri || row.transfers.length) {
    const group = node("div", "", { className: "receipt-history-links" });
    if (row.package) {
      const label = [...new Set([row.package.title, row.package.tracking_number])].filter(Boolean).join(" · ");
      group.append(node("a", label ? t.openPackage + " · " + label : t.openPackage, { href: row.package.url }));
    }
    if (row.order_origin?.uri) group.append(node("a", t.openOrder, { href: familyAddress(row.order_origin) }));
    group.append(...row.transfers.map((transfer) => transferItem(row, transfer)));
    li.append(group);
  }
  return li;
}

let version = 0;
async function load(focus = false) {
  const ticket = ++version;
  linkHandle?.disconnect();
  linkHandle = undefined;
  const [hash, search] = location.hash.split("?");
  panel.hidden = hash !== "#receipt-history";
  if (panel.hidden) return;
  const params = new URLSearchParams(search);
  const shipment = params.get("shipment") || "";
  const receipt = params.get("receipt") || "";
  const packageId = params.get("package") || "";
  if (focus || receipt) {
    title.focus({ preventScroll: true });
    panel.scrollIntoView();
  }
  const query = params.get("q") || "";
  const view = views.includes(params.get("view")) ? params.get("view") : "all";
  const page = Math.max(1, parseInt(params.get("page"), 10) || 1);
  input.value = query;
  clear.hidden = !query;
  clear.href = address({ view, packageId });
  packageFilter.hidden = !packageId;
  clearPackage.href = address({ query, view });
  back.textContent = packageId ? t.backPackage : t.back;
  back.href = packageId ? "/shipments/#/envio/" + encodeURIComponent(packageId) + "?from=family" : "#today";
  filters.replaceChildren(...views.map((value) => {
    const link = node("a", t[value], { href: address({ query, view: value, packageId }), className: "today-more" });
    if (value === view) link.setAttribute("aria-current", "page");
    return link;
  }));
  const status = node("p", t.loading);
  status.setAttribute("role", "status");
  content.replaceChildren(status);
  try {
    const args = new URLSearchParams({ query, view, offset: (page - 1) * pageSize, limit: pageSize });
    if (packageId) args.set("package", packageId);
    if (receipt) {
      if (shipment) args.set("shipment", shipment);
      args.set("receipt", receipt);
    }
    const result = await request("/api/receipts/history?" + args);
    if (ticket !== version) return;
    if (result.state === "error") throw new Error();
    if (result.state === "off") {
      status.textContent = t.off;
      return;
    }
    if (!result.items.length) {
      if (page > 1 && result.count) location.replace(address({ query, view, page: Math.ceil(result.count / pageSize), packageId }));
      else {
        if (receipt) history.replaceState(null, "", address({ query, view, packageId }));
        status.textContent = query ? t.unmatched : { open: t.noOpen, confirmed: t.noConfirmed }[view] || (packageId ? t.emptyPackage : t.empty);
      }
      return;
    }
    const currentPage = Math.floor(result.offset / result.limit) + 1;
    const origin = new URLSearchParams({ history_q: query, history_view: view, history_page: currentPage });
    if (packageId) origin.set("history_package", packageId);
    const list = node("ul", "", { className: "today-list receipt-history-list" });
    let target;
    for (const row of result.items) {
      const item = entry(row, origin);
      if (row.receipt === receipt && (!shipment || row.shipment === shipment)) target = item.firstElementChild;
      list.append(item);
    }
    content.replaceChildren(list);
    if (receipt) {
      history.replaceState(null, "", address({ query, view, page: currentPage, shipment, receipt: target ? receipt : "", packageId }));
      target?.focus({ preventScroll: true });
      target?.scrollIntoView({ block: "nearest" });
    }
    if (list.querySelector("a[href^=\"hoard://\"]")) showFamilyLinks(list);
    if (result.count <= result.limit) return;
    const pager = node("div", "", { className: "receipt-pager" });
    if (currentPage > 1) pager.append(node("a", t.previous, { href: address({ query, view, page: currentPage - 1, packageId }), className: "today-more" }));
    pager.append(node("span", t.range(result.offset + 1, result.offset + result.items.length, result.count)));
    if (result.offset + result.items.length < result.count) {
      pager.append(node("a", t.next, { href: address({ query, view, page: currentPage + 1, packageId }), className: "today-more" }));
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
  const params = new URLSearchParams(location.hash.split("?")[1]);
  const url = address({ query: input.value.trim(), view: params.get("view") || "all", packageId: params.get("package") || "" });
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
