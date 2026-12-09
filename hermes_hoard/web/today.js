import { node, request, rootLanguage } from "./module-actions.js";

const lang = rootLanguage();
const labels = {
  es: {
    title: "Hoy en Hermes", shipments: "Envíos", travel: "Viajes", products: "Productos",
    loading: "Cargando…", off: "Módulo desactivado", empty: "Nada pendiente.", error: "No se ha podido cargar este apartado.",
    retry: "Reintentar", more: "Ver todo", shipment: "Envío", trip: "Viaje", segment: "Tramo", target: "Producto", watcher: "Vigilante",
    arrival: "Entrega prevista hoy", pickup: "Recoger paquete", customs_payment: "Pagar aduanas", customs_documents: "Presentar documentos",
    address: "Corregir dirección", failed_attempt: "Entrega fallida", exception: "Incidencia", checkin: "Facturación",
    RESTOCK: "Reposición", PREORDER_OPEN: "Preventa", SALE_OPEN: "Venta abierta", PRICE_DROP: "Bajada de precio", alert: "Aviso",
    preparations: (count) => count === 1 ? "1 preparativo pendiente" : count + " preparativos pendientes",
    overdue: (count) => count + " fuera de plazo",
    purchase_receipt: (record, number) => record.pending === 1
      ? number.format(record.quantity) + " " + record.unit + " por recibir"
      : record.pending + " líneas por recibir",
  },
  en: {
    title: "Today in Hermes", shipments: "Shipments", travel: "Trips", products: "Products",
    loading: "Loading…", off: "Module is off", empty: "Nothing pending.", error: "This section could not be loaded.",
    retry: "Retry", more: "View all", shipment: "Shipment", trip: "Trip", segment: "Segment", target: "Product", watcher: "Watcher",
    arrival: "Expected today", pickup: "Collect parcel", customs_payment: "Pay customs", customs_documents: "Provide documents",
    address: "Correct address", failed_attempt: "Delivery attempt failed", exception: "Delivery issue", checkin: "Check-in",
    RESTOCK: "Restock", PREORDER_OPEN: "Pre-order", SALE_OPEN: "On sale", PRICE_DROP: "Price drop", alert: "Alert",
    preparations: (count) => count === 1 ? "1 preparation pending" : count + " preparations pending",
    overdue: (count) => count + " overdue",
    purchase_receipt: (record, number) => record.pending === 1
      ? number.format(record.quantity) + " " + record.unit + " left to receive"
      : record.pending + " lines left to receive",
  },
};
const text = labels[lang] || labels.es;
const destinations = { shipments: "/shipments/", travel: "/shipments/#/viajes", products: "/products/" };
const outlet = document.querySelector("#today-sections");
document.querySelector("#today-title").textContent = text.title;
const formatter = new Intl.DateTimeFormat(lang === "en" ? "en-GB" : "es-ES", { day: "numeric", month: "short" });
const quantityFormat = new Intl.NumberFormat(lang === "en" ? "en-GB" : "es-ES", { maximumFractionDigits: 12 });

function context(record) {
  if (record.reason === "purchase_receipt") return text.purchase_receipt(record, quantityFormat);
  const reason = record.reason === "preparations"
    ? text.preparations(record.pending) + (record.overdue ? " · " + text.overdue(record.overdue) : "")
    : text[record.reason] || text.alert;
  const day = record.date?.slice(0, 10);
  const date = day && new Date(day + "T12:00:00");
  return date && !Number.isNaN(date.valueOf()) ? reason + " · " + formatter.format(date) : reason;
}

function section(key) {
  const area = node("section", "", { className: "today-column" });
  const title = node("h3", text[key], { id: "today-" + key });
  area.setAttribute("aria-labelledby", title.id);
  const body = node("div");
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
      if (!result.items.length) return status(text.empty);
      const list = node("ul", "", { className: "today-list" });
      for (const record of result.items) {
        const row = node("li");
        const link = node("a", "", { href: record.url });
        link.append(node("strong", record.title || text[record.kind]), node("span", context(record)));
        row.append(link);
        list.append(row);
      }
      body.replaceChildren(list, node("a", text.more, { href: destinations[key], className: "today-more" }));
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
const reload = Object.keys(destinations).map(section);
const refresh = () => { reload.forEach((load) => void load()); };
document.addEventListener("hermes-modules-changed", refresh);
window.addEventListener("pageshow", (event) => { if (event.persisted) refresh(); });
refresh();
