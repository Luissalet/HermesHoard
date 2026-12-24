import { node, request, rootLanguage } from "./module-actions.js";
import { send } from "./outbox.js";

const lang = rootLanguage();
const copy = {
  es: { title: "Preparativos de viaje", back: "Volver a Hoy", all: "Todos los pendientes", overdue: "Vencidos",
    upcoming: "Próximos", undated: "Sin fecha", filters: "Filtrar preparativos", empty: "No hay preparativos en este filtro.",
    itemOverdue: "Fuera de plazo", loading: "Cargando preparativos…", off: "El módulo de Envíos está desactivado.",
    failed: "No se han podido cargar los preparativos.", saveFailed: "No se ha podido completar el preparativo.",
    queued: "Se enviará cuando haya red.", retry: "Reintentar", complete: "Completar", previous: "Anterior", next: "Siguiente",
    range: (first, last, total) => first + "–" + last + " de " + total },
  en: { title: "Trip preparations", back: "Back to Today", all: "All pending", overdue: "Overdue",
    upcoming: "Upcoming", undated: "Undated", filters: "Filter preparations", empty: "No preparations match this filter.",
    itemOverdue: "Overdue", loading: "Loading preparations…", off: "The Shipments module is off.",
    failed: "Could not load preparations.", saveFailed: "Could not complete the preparation.",
    queued: "It will be sent when there is network.", retry: "Retry", complete: "Complete", previous: "Previous", next: "Next",
    range: (first, last, total) => first + "–" + last + " of " + total },
};
const t = copy[lang] || copy.es;
const pageSize = 12;
const views = ["all", "overdue", "upcoming", "undated"];
const panel = document.getElementById("trip-preparations-board");
const title = document.getElementById("preparation-board-title");
const filters = document.getElementById("preparation-board-filters");
const content = document.getElementById("preparation-board-items");
const formatter = new Intl.DateTimeFormat(lang === "en" ? "en-GB" : "es-ES", { day: "numeric", month: "short", year: "numeric" });
title.textContent = t.title;
filters.setAttribute("aria-label", t.filters);
document.getElementById("preparation-board-back").textContent = t.back;

function address(view, page = 1, trip = "", task = "") {
  const query = new URLSearchParams();
  if (view !== "all") query.set("view", view);
  if (page > 1) query.set("page", page);
  if (trip && task) query.set("trip", trip);
  if (task) query.set("task", task);
  return "#trip-preparations-board" + (query.size ? "?" + query : "");
}

function metadata(row) {
  const day = row.date ? new Date(row.date + "T12:00:00") : null;
  const when = day && !Number.isNaN(day.valueOf()) ? formatter.format(day) : t.undated;
  return [row.trip_title, when, row.state === "overdue" ? t.itemOverdue : ""].filter(Boolean).join(" · ");
}

async function complete(row, button, status) {
  button.disabled = true;
  status.textContent = "";
  try {
    const result = await send("trip_preparation_set", "/api/trip-preparations", { trip: row.trip, task: row.task, done: true });
    if (result.queued) {
      status.textContent = t.queued;
      return;
    }
    document.dispatchEvent(new Event("hermes-preparation-changed"));
    await load(true);
  } catch {
    status.textContent = t.saveFailed;
    button.disabled = false;
  }
}

let version = 0;
async function load(focus = false) {
  const ticket = ++version;
  const [locationHash, search] = location.hash.split("?");
  panel.hidden = locationHash !== "#trip-preparations-board";
  if (panel.hidden) return;
  const params = new URLSearchParams(search);
  const task = params.get("task") || "";
  const trip = params.get("trip") || "";
  if (focus || task) {
    title.focus({ preventScroll: true });
    panel.scrollIntoView();
  }
  const view = views.includes(params.get("view")) ? params.get("view") : "all";
  const page = Math.max(1, parseInt(params.get("page"), 10) || 1);
  filters.replaceChildren(...views.map((value) => {
    const link = node("a", t[value], { href: address(value), className: "today-more" });
    if (value === view) link.setAttribute("aria-current", "page");
    return link;
  }));
  const status = node("p", t.loading);
  status.setAttribute("role", "status");
  content.replaceChildren(status);
  try {
    const query = new URLSearchParams({ view, offset: (page - 1) * pageSize, limit: pageSize });
    if (task) {
      query.set("task", task);
      if (trip) query.set("trip", trip);
    }
    const result = await request("/api/preparations/board?" + query);
    if (ticket !== version) return;
    if (result.state === "error") throw new Error();
    if (result.state === "off") {
      status.textContent = t.off;
      return;
    }
    if (!result.items.length) {
      if (page > 1 && result.count) location.replace(address(view, Math.ceil(result.count / pageSize)));
      else {
        if (task) history.replaceState(null, "", address(view));
        status.textContent = t.empty;
      }
      return;
    }
    status.textContent = "";
    const list = node("ul", "", { className: "today-list preparation-board-list" });
    const currentPage = Math.floor(result.offset / result.limit) + 1;
    const origin = new URLSearchParams({ board: view, board_page: currentPage });
    let target;
    for (const row of result.items) {
      const entry = node("li");
      const link = node("a", "", { href: row.url + "&" + origin });
      if (row.task === task && (!trip || row.trip === trip)) target = link;
      link.append(node("strong", row.title), node("span", metadata(row)));
      const button = node("button", t.complete, { type: "button", className: "secondary" });
      button.setAttribute("aria-label", t.complete + " · " + row.title);
      button.onclick = () => void complete(row, button, status);
      entry.append(link, button);
      list.append(entry);
    }
    content.replaceChildren(list, status);
    if (task) {
      history.replaceState(null, "", address(view, currentPage, target ? trip : "", target ? task : ""));
      target?.focus();
    }
    if (result.count > result.limit) {
      const pager = node("div", "", { className: "receipt-pager" });
      if (currentPage > 1) pager.append(node("a", t.previous, { href: address(view, currentPage - 1), className: "today-more" }));
      pager.append(node("span", t.range(result.offset + 1, result.offset + result.items.length, result.count)));
      if (result.offset + result.items.length < result.count) {
        pager.append(node("a", t.next, { href: address(view, currentPage + 1), className: "today-more" }));
      }
      content.append(pager);
    }
  } catch {
    if (ticket !== version) return;
    status.textContent = t.failed;
    const retry = node("button", t.retry, { type: "button", className: "secondary" });
    retry.onclick = () => load();
    content.append(retry);
  }
}

window.addEventListener("hashchange", () => void load(true));
document.addEventListener("hermes-outbox-sent", () => void load());
window.addEventListener("pageshow", (event) => { if (event.persisted) void load(); });
document.addEventListener("hermes-modules-changed", () => void load());
void load();
window.addEventListener("load", () => {
  requestAnimationFrame(() => { if (!panel.hidden) panel.scrollIntoView(); });
}, { once: true });
