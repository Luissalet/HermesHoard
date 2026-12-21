// The order lines still to receive, by shipment.
import { node, request, rootLanguage } from "./module-actions.js";

const lang = rootLanguage();
const labels = {
  es: { loading: "Cargando…", off: "Módulo desactivado", empty: "Nada pendiente.", error: "No se ha podido cargar este apartado.", retry: "Reintentar", shipment: "Envío",
    receiptList: "Recepciones pendientes", back: "Volver a Hoy", previous: "Anterior", next: "Siguiente", range: (first, last, count) => first + "–" + last + " de " + count },
  en: { loading: "Loading…", off: "Module is off", empty: "Nothing pending.", error: "This section could not be loaded.", retry: "Retry", shipment: "Shipment",
    receiptList: "Pending receipts", back: "Back to Today", previous: "Previous", next: "Next", range: (first, last, count) => first + "–" + last + " of " + count },
};
const text = labels[lang] || labels.es;
const quantityFormat = new Intl.NumberFormat(lang === "en" ? "en-GB" : "es-ES", { maximumFractionDigits: 12 });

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

const refresh = () => void loadReceipts();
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
