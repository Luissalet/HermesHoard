import { node, request, rootLanguage } from "./module-actions.js";

const lang = rootLanguage();
const labels = {
  es: {
    title: "Hoy en Hermes", shipments: "Envíos", travel: "Viajes", products: "Productos",
    loading: "Cargando…", off: "Módulo desactivado", empty: "Nada pendiente.", error: "No se ha podido cargar este apartado.",
    retry: "Reintentar", more: "Ver todo", shipment: "Envío", trip: "Viaje", segment: "Tramo", target: "Producto", watcher: "Vigilante",
    receiptList: "Recepciones pendientes", allReceipts: "Ver todas las recepciones pendientes", back: "Volver a Hoy",
    allPreparations: "Ver todos los preparativos",
    previous: "Anterior", next: "Siguiente", range: (first, last, count) => first + "–" + last + " de " + count,
    arrival: "Entrega prevista hoy", pickup: "Recoger paquete", customs_payment: "Pagar aduanas", customs_documents: "Presentar documentos",
    address: "Corregir dirección", failed_attempt: "Entrega fallida", exception: "Incidencia", checkin: "Facturación",
    departure_plan: "Aviso de salida", departure_overdue: "Aviso de salida vencido",
    RESTOCK: "Reposición", PREORDER_OPEN: "Preventa", SALE_OPEN: "Venta abierta", PRICE_DROP: "Bajada de precio", alert: "Aviso",
    preparations: (count) => count === 1 ? "1 preparativo pendiente" : count + " preparativos pendientes",
    overdue: (count) => count + " fuera de plazo",
    purchase_receipt: (record, number) => record.pending === 1
      ? number.format(record.quantity) + " " + record.unit + " por recibir"
      : record.pending + " líneas por recibir",
    purchase_surplus: (record, number) => "Recibido de más · " + number.format(record.quantity) + " " + record.unit + " · " + record.line_title,
    package_receipt: (record, number) => "Entregado · " + (record.pending === 1
      ? number.format(record.quantity) + " " + record.unit : record.pending + " líneas") + " por registrar",
  },
  en: {
    title: "Today in Hermes", shipments: "Shipments", travel: "Trips", products: "Products",
    loading: "Loading…", off: "Module is off", empty: "Nothing pending.", error: "This section could not be loaded.",
    retry: "Retry", more: "View all", shipment: "Shipment", trip: "Trip", segment: "Segment", target: "Product", watcher: "Watcher",
    receiptList: "Pending receipts", allReceipts: "See all pending receipts", back: "Back to Today",
    allPreparations: "See all preparations",
    previous: "Previous", next: "Next", range: (first, last, count) => first + "–" + last + " of " + count,
    arrival: "Expected today", pickup: "Collect parcel", customs_payment: "Pay customs", customs_documents: "Provide documents",
    address: "Correct address", failed_attempt: "Delivery attempt failed", exception: "Delivery issue", checkin: "Check-in",
    departure_plan: "Departure reminder", departure_overdue: "Overdue departure reminder",
    RESTOCK: "Restock", PREORDER_OPEN: "Pre-order", SALE_OPEN: "On sale", PRICE_DROP: "Price drop", alert: "Alert",
    preparations: (count) => count === 1 ? "1 preparation pending" : count + " preparations pending",
    overdue: (count) => count + " overdue",
    purchase_receipt: (record, number) => record.pending === 1
      ? number.format(record.quantity) + " " + record.unit + " left to receive"
      : record.pending + " lines left to receive",
    purchase_surplus: (record, number) => "Received in excess · " + number.format(record.quantity) + " " + record.unit + " · " + record.line_title,
    package_receipt: (record, number) => "Delivered · " + (record.pending === 1
      ? number.format(record.quantity) + " " + record.unit : record.pending + " lines") + " to record",
  },
};
const text = labels[lang] || labels.es;
const destinations = { shipments: "/shipments/", travel: "/shipments/#/viajes", products: "/products/" };
const outlet = document.querySelector("#today-sections");
document.querySelector("#today-title").textContent = text.title;
const formatter = new Intl.DateTimeFormat(lang === "en" ? "en-GB" : "es-ES", { day: "numeric", month: "short" });
const departureFormat = new Intl.DateTimeFormat(lang === "en" ? "en-GB" : "es-ES",
  { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" });
const receiptHistoryLabel = lang === "en" ? "Receipt history" : "Historial de recepciones";
const quantityFormat = new Intl.NumberFormat(lang === "en" ? "en-GB" : "es-ES", { maximumFractionDigits: 12 });

function context(record) {
  if (["purchase_receipt", "package_receipt", "purchase_surplus"].includes(record.reason)) {
    return text[record.reason](record, quantityFormat);
  }
  if (record.reason === "departure_plan") {
    const reason = record.overdue ? text.departure_overdue : text.departure_plan;
    return reason + " · " + departureFormat.format(new Date(record.starts_at));
  }
  const reason = record.reason === "preparations"
    ? text.preparations(record.pending) + (record.overdue ? " · " + text.overdue(record.overdue) : "")
    : text[record.reason] || text.alert;
  const day = record.date?.slice(0, 10);
  const date = day && new Date(day + "T12:00:00");
  const detail = date && !Number.isNaN(date.valueOf()) ? reason + " · " + formatter.format(date) : reason;
  return record.preparation ? record.preparation + " · " + detail : detail;
}

function section(key) {
  const area = node("section", "", { className: "today-column" });
  const title = node("h3", text[key], { id: "today-" + key });
  area.setAttribute("aria-labelledby", title.id);
  const body = node("div");
  const extra = key === "shipments" ? node("a", text.allReceipts, { href: "#pending-receipts", className: "today-more" })
    : key === "travel" ? node("a", text.allPreparations, { href: "#trip-preparations-board", className: "today-more" }) : null;
  const historyLink = key === "shipments"
    ? node("a", receiptHistoryLabel, { href: "#receipt-history", className: "today-more" }) : null;
  const status = (message) => {
    const p = node("p", message);
    p.setAttribute("role", "status");
    body.replaceChildren(p);
  };
  area.append(title, body);
  outlet.append(area);
  let current = 0;
  async function load() {
    const ticket = ++current;
    status(text.loading);
    try {
      const result = await request("/api/today/" + key);
      if (ticket !== current) return;
      if (result.state === "error") throw new Error();
      if (result.state === "off") return status(text.off);
      if (!result.items.length) {
        status(text.empty);
        if (extra) body.append(extra);
        if (historyLink) body.append(node("br"), historyLink);
        return;
      }
      const list = node("ul", "", { className: "today-list" });
      for (const record of result.items) {
        const row = node("li");
        if (record.uri) { row.dataset.hoardThing = record.uri; row.dataset.hoardTitle = record.title || text[record.kind]; }
        const link = node("a", "", { href: record.url });
        link.append(node("strong", record.title || text[record.kind]), node("span", context(record)));
        row.append(link);
        list.append(row);
      }
      body.replaceChildren(list, node("a", text.more, { href: destinations[key], className: "today-more" }));
      if (extra) body.append(node("br"), extra);
      if (historyLink) body.append(node("br"), historyLink);
    } catch {
      if (ticket !== current) return;
      status(text.error);
      const retry = node("button", text.retry, { type: "button", className: "secondary" });
      retry.onclick = load;
      body.append(retry);
    }
  }
  return load;
}

const pendingPanel = document.getElementById("pending-receipts");
const pendingTitle = document.getElementById("pending-receipts-title");
const pendingItems = document.getElementById("pending-receipts-items");
document.getElementById("pending-receipts-back").textContent = text.back;
pendingTitle.textContent = text.receiptList;
const pageSize = 12;

function pageAddress(page, shipment, line) {
  const search = new URLSearchParams();
  if (page > 1) search.set("page", page);
  if (shipment) search.set("shipment", shipment);
  if (shipment && line) search.set("line", line);
  return "#pending-receipts" + (search.size ? "?" + search : "");
}

let receiptVersion = 0;
async function loadReceipts(focus = false) {
  const version = ++receiptVersion;
  const [hash, query] = location.hash.split("?");
  pendingPanel.hidden = hash !== "#pending-receipts";
  if (pendingPanel.hidden) return;
  if (focus) {
    pendingTitle.focus({ preventScroll: true });
    pendingPanel.scrollIntoView();
  }
  const queryParams = new URLSearchParams(query);
  const page = Math.max(1, parseInt(queryParams.get("page"), 10) || 1);
  const shipment = queryParams.get("shipment") || "";
  const lineId = queryParams.get("line") || "";
  const status = node("p", text.loading);
  status.setAttribute("role", "status");
  pendingItems.replaceChildren(status);
  try {
    const result = await request("/api/pending-receipts?" + new URLSearchParams({ offset: (page - 1) * pageSize, limit: pageSize, shipment }));
    if (version !== receiptVersion) return;
    if (result.state === "error") throw new Error();
    if (result.state === "off") {
      status.textContent = text.off;
      return;
    }
    if (!result.items.length) {
      if (page > 1 && result.count) location.replace(pageAddress(Math.ceil(result.count / pageSize)));
      else {
        status.textContent = text.empty;
        if (shipment) {
          history.replaceState(null, "", pageAddress(1));
          pendingTitle.focus({ preventScroll: true });
        }
      }
      return;
    }
    const currentPage = Math.floor(result.offset / pageSize) + 1;
    const restored = result.items.find((record) => record.shipment === shipment);
    const restoredLine = !!lineId && restored?.lines.some((line) => line.line_id === lineId);
    if (shipment && (currentPage !== page || !restored || (lineId && !restoredLine))) {
      history.replaceState(null, "", pageAddress(currentPage, restored ? shipment : "", restoredLine ? lineId : ""));
    }
    const list = node("ul", "", { className: "today-list pending-receipt-list" });
    let restoredLink;
    for (const record of result.items) {
      const row = node("li");
      if (record.uri) { row.dataset.hoardThing = record.uri; row.dataset.hoardTitle = record.title || text.shipment; }
      const origin = "&pending_page=" + currentPage;
      const link = node("a", "", { href: record.url + origin });
      if (record === restored) restoredLink = link;
      link.append(node("strong", record.title || text.shipment));
      const lines = node("div", "", { className: "pending-receipt-lines" });
      for (const line of record.lines) {
        const item = node("a", line.title + " · " + quantityFormat.format(line.quantity) + " " + line.unit, { href: line.url + origin });
        if (record === restored && line.line_id === lineId) restoredLink = item;
        lines.append(item);
      }
      row.append(link, lines);
      list.append(row);
    }
    pendingItems.replaceChildren(list);
    if (result.count > result.limit) {
      const pager = node("div", "", { className: "receipt-pager" });
      if (currentPage > 1) pager.append(node("a", text.previous, { href: pageAddress(currentPage - 1), className: "today-more" }));
      pager.append(node("span", text.range(result.offset + 1, result.offset + result.items.length, result.count)));
      if (result.offset + result.items.length < result.count) {
        pager.append(node("a", text.next, { href: pageAddress(currentPage + 1), className: "today-more" }));
      }
      pendingItems.append(pager);
    }
    if (shipment) requestAnimationFrame(() => {
      if (version !== receiptVersion) return;
      const target = restoredLink || pendingTitle;
      target.focus({ preventScroll: true });
      target.scrollIntoView({ block: "nearest" });
    });
  } catch {
    if (version !== receiptVersion) return;
    status.textContent = text.error;
    const retry = node("button", text.retry, { type: "button", className: "secondary" });
    retry.onclick = () => loadReceipts();
    pendingItems.append(retry);
  }
}

const reload = Object.keys(destinations).map(section);
const refresh = () => { reload.forEach((load) => void load()); void loadReceipts(); };
document.addEventListener("hermes-modules-changed", refresh);
document.addEventListener("hermes-preparation-changed", refresh);
window.addEventListener("pageshow", (event) => { if (event.persisted) refresh(); });
window.addEventListener("hashchange", () => void loadReceipts(true));
refresh();
if (location.hash.startsWith("#pending-receipts")) {
  window.addEventListener("load", () => {
    requestAnimationFrame(() => { if (!pendingPanel.hidden) pendingPanel.scrollIntoView(); });
  }, { once: true });
}
