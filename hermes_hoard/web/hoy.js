// The home page: what needs you, what is on its way and the trip in hand. It paints the last answer kept on this device at
// once and replaces it when the network answers; every action works without a network and goes out later.
import { board, counts, reach } from "./shell.js";
import { tool, send } from "./outbox.js";
import { rootLanguage } from "./module-actions.js";
import { openFile, addFile } from "./files.js";

const lang = rootLanguage(), en = lang === "en", loc = en ? "en-GB" : "es-ES";
const T = en ? {
  needs: "Needs you", coming: "On the way", offers: "Offers", later: "Later in the trip", files: "Files", prep: "Preparations", notes: "Notes", trips: "Next trips",
  none: "Nothing needs you now", first: "Shipments, trips and offers show here", on: "Turn functions on", off: (x) => `${x} is off`, turn: "Turn on",
  ship: "Shipments and trips", prod: "Products", fail: (x) => `${x} did not answer`, retry: "Retry", kept: (t) => `No network. As it was ${t}`,
  received: "Received", collected: "Collected", done: "Done", seen: "Seen", shop: "Open shop", track: "Tracking", checkin: "Check in", to: "to", undo: "Undo", undone: "Undone", copied: "Copied",
  queued: "It will go out when there is network", today: "today", tomorrow: "tomorrow", yesterday: "yesterday", until: "until", code: "Code", from: "from", was: "was",
  pickup: "Collect at", customs_payment: "Pay customs", customs_documents: "Provide documents", address: "Correct the address", failed_attempt: "Delivery failed",
  exception: "Delivery problem", checkinopen: "Check-in open", departure_plan: "Leave at", RESTOCK: "Back in stock", PREORDER_OPEN: "Pre-order open", SALE_OPEN: "On sale",
  PRICE_DROP: "Price drop", late: "late", term: "Terminal", gate: "Gate", coach: "Coach", seat: "Seat", ref: "Reference", in: "Check-in", out: "Check-out", start: "Starts",
  end: "Ends", map: "Directions", pass: "Boarding pass", ticket: "Ticket", add: "Add file", whole: "See trip", reviewParcels: (n) => n === 1 ? "An email that may be a parcel" : `${n} emails that may be parcels`, reviewTrips: (n) => n === 1 ? "An email that may be a booking" : `${n} emails that may be bookings`, look: "Review",
  due: (n) => n === 1 ? "It was due yesterday" : `It was due ${n} days ago`, came: "Did it arrive?", yes: "It arrived", notyet: "Not yet", noted: "Noted, it will not ask again", before: (d) => `by ${d}`, unsent: "not sent yet", since: (n) => `They told you ${n} days ago`,
  closed: (n) => n === 1 ? "1 closed by itself" : `${n} closed by themselves`, NEW_LISTING: "New listing", pages: (n) => n === 1 ? "1 new page" : `${n} new pages`, see: "See",
  addPass: "Add boarding pass", newprep: "Add a preparation", save: "Add", lines: (n) => `${n} lines to receive`, quantity: "to receive", extra: "received in excess", delivered: "Delivered, not recorded",
  pax: "Passengers", flown: "Now", copy: "Copy", purchase: "Record", tel: "Number", drag: "",
} : {
  needs: "Te toca", coming: "En camino", offers: "Ofertas", later: "Después en el viaje", files: "Archivos", prep: "Preparativos", notes: "Notas", trips: "Próximos viajes",
  none: "Ahora no hay nada pendiente", first: "Aquí salen los envíos, los viajes y las ofertas", on: "Activar funciones", off: (x) => `${x} está apagado`, turn: "Encender",
  ship: "Envíos y viajes", prod: "Productos", fail: (x) => `${x} no ha contestado`, retry: "Reintentar", kept: (t) => `Sin red. Así estaba ${t}`,
  received: "Recibido", collected: "Recogido", done: "Hecho", seen: "Visto", shop: "Abrir tienda", track: "Seguimiento", checkin: "Facturar", to: "a", undo: "Deshacer", undone: "Deshecho", copied: "Copiado",
  queued: "Se enviará cuando haya red", today: "hoy", tomorrow: "mañana", yesterday: "ayer", until: "hasta el", code: "Código", from: "desde", was: "antes",
  pickup: "Recoger en", customs_payment: "Pagar la aduana", customs_documents: "Presentar documentos", address: "Corregir la dirección", failed_attempt: "Entrega fallida",
  exception: "Problema con la entrega", checkinopen: "Facturación abierta", departure_plan: "Salir a las", RESTOCK: "Vuelve a haber", PREORDER_OPEN: "Preventa abierta", SALE_OPEN: "A la venta",
  PRICE_DROP: "Baja de precio", late: "con retraso", term: "Terminal", gate: "Puerta", coach: "Coche", seat: "Asiento", ref: "Localizador", in: "Entrada", out: "Salida", start: "Empieza",
  end: "Termina", map: "Cómo llegar", pass: "Tarjeta de embarque", ticket: "Billete", add: "Añadir archivo", whole: "Ver viaje", reviewParcels: (n) => n === 1 ? "Un correo que puede ser un envío" : `${n} correos que pueden ser envíos`, reviewTrips: (n) => n === 1 ? "Un correo que puede ser una reserva" : `${n} correos que pueden ser reservas`, look: "Revisar",
  due: (n) => n === 1 ? "Debía llegar ayer" : `Debía llegar hace ${n} días`, came: "¿Te llegó?", yes: "Me llegó", notyet: "Aún no", noted: "Anotado, no pregunta más", before: (d) => `antes del ${d}`, unsent: "sin enviar", since: (n) => `Te avisaron hace ${n} días`,
  closed: (n) => n === 1 ? "1 cerrado solo" : `${n} cerrados solos`, NEW_LISTING: "Anuncio nuevo", pages: (n) => n === 1 ? "1 página nueva" : `${n} páginas nuevas`, see: "Ver",
  addPass: "Añadir tarjeta de embarque", newprep: "Añadir un preparativo", save: "Añadir", lines: (n) => `${n} líneas por recibir`, quantity: "por recibir", extra: "recibido de más", delivered: "Entregado, sin registrar",
  pax: "Pasajeros", flown: "Ahora", copy: "Copiar", purchase: "Registrar", tel: "Número", drag: "",
};
const out = document.querySelector("#today");
const PATHS = {
  shipment: "M4 8l8-4 8 4v8l-8 4-8-4zM4 8l8 4 8-4M12 12v8", target: "M4 4h7.5l8.500 8.500-7.500 7.500L4 11.500zM8 8h.01", watcher: "M4 4h7.500l8.500 8.500-7.500 7.500L4 11.500zM8 8h.01",
  flight: "M4 19.500h16M5 13l2.200.6 3-2.400-4.400-4.600 1.900-.5 6 3 3.600-2.800c1-.7 2.400-.3 2.600.4.2.8-.4 1.500-1.400 2L7.300 16z", train: "M7 4h10v12H7zM7 10h10M9.500 13h.01M14.500 13h.01M9 16l-2 4M15 16l2 4",
  bus: "M5 5h14v11H5zM5 11h14M8 16v3M16 16v3", ferry: "M4 14h16l-2 5H6zM7 14V8h10v6M12 4v4", car: "M4 16v-4l2-5h12l2 5v4zM4 12h16M7 16v2M17 16v2", lodging: "M4 6v13M4 15h16v4M20 15v-3a3 3 0 0 0-3-3H9v6M6.500 11.500h.01",
  event: "M5 6h14v4a2 2 0 0 0 0 4v4H5v-4a2 2 0 0 0 0-4zM14 6v12", mail: "M4 6h16v12H4zM4 7l8 6 8-6", trip: "M5 8h14v11H5zM9 8V5h6v3", pdf: "M6 3.500h8l4 4v13H6zM14 3.500v4h4", copy: "M8 8h11v11H8zM5 16V5h11",
};
const svg = (d, size = 18) => { const s = document.createElementNS("http://www.w3.org/2000/svg", "svg"); s.setAttribute("viewBox", "0 0 24 24"); s.setAttribute("width", size); s.setAttribute("height", size); s.setAttribute("aria-hidden", "true"); s.setAttribute("class", "hy-ico"); const p = document.createElementNS(s.namespaceURI, "path"); p.setAttribute("d", PATHS[d] || PATHS.trip); s.append(p); return s; };
function h(tag, props, ...kids) {
  const node = document.createElement(tag);
  for (const [k, v] of Object.entries(props || {})) {
    if (v === undefined || v === null || v === false) continue;
    if (k.startsWith("on")) node.addEventListener(k.slice(2), v);
    else if (k === "class") node.className = v;
    else if (k in node && k !== "list" && k !== "href") node[k] = v;
    else node.setAttribute(k, v === true ? "" : v);
  }
  node.append(...kids.flat().filter((x) => x !== null && x !== undefined && x !== false && x !== ""));
  return node;
}

// ---- dates and money
const iso = (d) => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
function day(value, { bare } = {}) {
  if (!value) return "";
  const d = new Date(value.slice(0, 10) + "T12:00:00"), t = new Date();
  const gap = Math.round((d - new Date(iso(t) + "T12:00:00")) / 864e5);
  if (!bare && gap >= -1 && gap <= 1) return [T.yesterday, T.today, T.tomorrow][gap + 1];
  return new Intl.DateTimeFormat(loc, { weekday: "short", day: "numeric", month: "short" }).format(d).replace(/[.,]/g, "");
}
const ago = (value) => Math.round((new Date(iso(new Date()) + "T12:00:00") - new Date(value.slice(0, 10) + "T12:00:00")) / 864e5);
const hour = (value) => value?.includes("T") ? value.slice(11, 16) : "";
const money = (n, cur) => n == null ? "" : new Intl.NumberFormat(loc, { style: "currency", currency: cur || "EUR" }).format(n);
const web = (u) => /^https?:\/\//.test(u || "") ? u : "";

// ---- acting
let toastTimer = 0;
function toast(text, undo) {
  document.querySelector(".hy-toast")?.remove();
  const node = h("div", { class: "h-toast h-suelto hy-toast", role: "status" }, text, undo && h("button", { class: "h-btn h-btn-0 h-btn-s", type: "button", onclick: () => { node.remove(); undo(); } }, T.undo));
  document.body.append(node);
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => node.remove(), 5000);
}
async function act(run, said, undo) {
  try {
    const result = await run();
    toast(result.queued ? T.queued : said, undo && (() => act(undo, T.undone)));
    if (!result.queued) void load();
  } catch (error) { toast(error.message); void load(); }
}
const gone = new Set();                                   // rows just handled leave at once, before the network confirms
function handled(key, run, said, undo) {
  gone.add(key);
  paint();
  void act(run, said, undo && (() => { gone.delete(key); paint(); return undo(); }));
}
async function copy(text) {
  try { await navigator.clipboard.writeText(text); toast(T.copied); } catch { toast(text); }
}

// ---- rows
function row({ uri, icon, title, url, lines, side, actions, urgent, key }) {
  return h("li", { class: "hy-fila", tabIndex: uri ? 0 : undefined, "data-hoard-title": title, "data-key": key, "data-hoard-thing": uri },
    svg(icon), h("a", { class: "hy-que", href: url }, h("b", null, title), ...lines.filter(Boolean).map((l) => typeof l === "string" ? h("span", { title: l }, l) : l)),
    side && h("span", { class: "hy-lado" + (urgent ? " hy-urge" : "") }, side), actions?.length ? h("span", { class: "hy-hacer" }, ...actions) : null);
}
const link = (href, text, cls = "") => h("a", { class: "h-btn " + cls, href, target: "_blank", rel: "noopener" }, text);
const button = (text, onclick, cls = "") => h("button", { type: "button", class: "h-btn " + cls, onclick }, text);

let lead = true;                                            // one primary button on the page: the first thing that needs you
const first = () => { const cls = lead ? "h-btn-1" : ""; lead = false; return cls; };
// the shop and the carrier, without what the title says already
const whose = (r) => [...new Set([r.shop, r.carrier])].filter((v) => v && !r.title.toLowerCase().startsWith(v.toLowerCase())).join(", ");
function need(r) {
  const key = r.uri + r.reason;
  if (gone.has(key)) return null;
  const actions = [], lines = [];
  let side = r.date ? day(r.date) : "";
  if (r.kind === "shipment") {
    if (r.reason === "pickup") {
      lines.push(`${T.pickup} ${r.place || r.carrier}`);
      if (r.code) lines.push(h("button", { type: "button", class: "hy-cod", onclick: (e) => { e.preventDefault(); void copy(r.code); }, "aria-label": `${T.code} ${r.code}. ${T.copy}` }, h("small", null, T.code), r.code));
      side = r.date ? `${T.until} ${day(r.date, { bare: true })}` : "";
      if (!r.date && r.since && ago(r.since) > 2) lines.push(T.since(ago(r.since)));
      actions.push(button(T.collected, () => handled(key, () => tool("shipments", "shipment_received", { shipment: r.id }), T.collected, () => tool("shipments", "shipment_reopen", { shipment: r.id })), first()));
    } else if (r.reason === "overdue") {
      lines.push(`${T.due(r.overdue)}. ${T.came}`, whose(r));
      side = "";
      actions.push(button(T.yes, () => handled(key, () => tool("shipments", "shipment_received", { shipment: r.id }), T.received, () => tool("shipments", "shipment_reopen", { shipment: r.id }))),
        button(T.notyet, () => handled(key, () => tool("shipments", "shipment_waiting", { shipment: r.id }), T.noted)));
    } else if (["purchase_receipt", "package_receipt", "purchase_surplus"].includes(r.reason)) {
      const amount = r.quantity !== undefined ? `${new Intl.NumberFormat(loc).format(r.quantity)} ${r.unit || ""}` : "";
      lines.push(r.reason === "package_receipt" ? T.delivered : r.reason === "purchase_surplus" ? `${amount} ${T.extra}` : amount ? `${amount} ${T.quantity}` : T.lines(r.pending));
      side = "";
      actions.push(h("a", { class: "h-btn", href: r.url }, T.purchase));
    } else {
      lines.push(T[r.reason] || r.said, whose(r));
      if (web(r.tracking)) actions.push(link(r.tracking, T.track));
    }
  } else if (r.reason === "checkin") {
    lines.push(T.checkinopen);
    side = `${day(r.date)} ${hour(r.date)}`;
    if (web(r.link)) actions.push(link(r.link, T.checkin, first()));
    actions.push(button(T.done, () => handled(key, () => tool("shipments", "checkin_done", { segment: r.id }), T.done, () => tool("shipments", "checkin_done", { segment: r.id, done: false }))));
  } else if (r.reason === "departure_plan") {
    const at = new Date(r.starts_at);
    lines.push(`${T.departure_plan} ${new Intl.DateTimeFormat(loc, { hour: "2-digit", minute: "2-digit" }).format(at)}`);
    side = day(iso(at));
  }
  return row({ icon: r.kind === "shipment" ? "shipment" : r.reason === "checkin" ? "flight" : "trip", uri: r.uri, title: r.title, url: r.url, lines, side, actions, urgent: (r.overdue && r.reason !== "overdue") || r.reason === "pickup" || r.reason.startsWith("customs"), key });
}
const FRESH_S = 36 * 3600;                                    // what came back in stock two days ago does not run any more
const urgentOffer = (r) => ["RESTOCK", "PREORDER_OPEN", "SALE_OPEN", "CART_READY", "LOCAL_RESTOCK"].includes(r.reason) && Date.now() / 1000 - r.ts < FRESH_S;
function offer(r) {
  const key = r.uri + r.events.join();
  if (gone.has(key)) return null;
  let host = "";
  try { host = new URL(r.shop_url).hostname.replace(/^www\./, ""); } catch { /* no shop page */ }
  const price = r.price != null ? h("span", { class: "hy-precio" }, h("b", null, money(r.price, r.currency)), r.was > r.price && h("s", null, money(r.was, r.currency))) : null;
  const found = r.reason === "CANDIDATE_FOUND";             // pages found by a watcher: they are chosen in its page
  const shops = found ? new Intl.ListFormat(loc).format([...new Set((r.said || "").split("; ").map((x) => x.split(":")[0].trim()).filter(Boolean))]) : "";
  return row({ icon: "target", uri: r.uri, title: r.title, url: r.url, key, lines: [found ? `${T.pages(r.count || 1)}: ${shops}` : [T[r.reason] || r.said, host].filter(Boolean).join(", ")], side: price,
    actions: [found && h("a", { class: "h-btn", href: r.url }, T.see), !found && web(r.shop_url) && link(r.shop_url, T.shop, urgentOffer(r) ? first() : ""), button(T.seen, () => handled(key, () => tool("products", "events_mark_seen", { event_ids: r.events }), T.seen))].filter(Boolean) });
}
function parcel(r) {
  const key = r.uri + "in";
  if (gone.has(key)) return null;
  const now = iso(new Date()), range = r.date_from && r.date_to && r.date_from !== r.date_to;
  const from = r.unsent ? T.unsent : r.late ? day(r.due) : range && r.date_from <= now ? T.before(day(r.date_to, { bare: true })) : range ? `${day(r.date_from)} ${T.to} ${day(r.date_to)}` : day(r.date);
  return row({ icon: "shipment", uri: r.uri, title: r.title, url: r.url, key, urgent: r.late, side: from,
    lines: [r.late && r.overdue ? T.due(r.overdue) : [r.said, r.at].filter(Boolean).join(", "), whose(r)],
    actions: r.reason === "arrival" ? [button(T.received, () => handled(key, () => tool("shipments", "shipment_received", { shipment: r.id }), T.received, () => tool("shipments", "shipment_reopen", { shipment: r.id })))] : [] });
}
const block = (title, rows, more) => rows.length ? h("section", { class: "hy-bloque" }, h("h2", null, title, more), h("ul", null, ...rows)) : null;
// the pages of the travel notebook that wait to be kept or discarded
let pages = [];
async function notebook() {
  try {
    const response = await fetch("/api/journal/state");
    if (!response.ok) return;
    const { book, days } = await response.json();
    pages = days.filter((d) => d.page?.state === "proposed").slice(-3).map((d) => ({ uri: `hoard://hermes/page/${book.id}~${d.day}`, title: d.page.title, day: d.day }));
    paint();
  } catch { /* the ones known */ }
}
const waiting = (p) => { const url = "/cuaderno/#/pagina/" + p.day; return row({ uri: p.uri, icon: "trip", title: p.title || day(p.day, { bare: true }), url, lines: [en ? "The page of the day is ready" : "La página del día está lista"], side: day(p.day, { bare: true }), actions: [h("a", { class: "h-btn", href: url }, en ? "See it" : "Ver")] }); };

// ---- the trip in hand
let chosen = "";
const ends = (s) => s.arr_ts || (s.dep_ts || Date.parse((s.dep_local || s.start_date) + (s.dep_local?.includes("T") ? "" : "T23:59")) / 1000) + 5400;
const field = (label, value, onclick) => value ? h("div", null, h("dt", null, label), h("dd", null, onclick ? h("button", { type: "button", onclick, title: T.copy }, value, svg("copy", 13)) : value)) : null;

function ticket(s, trip) {
  const moves = ["flight", "train", "bus", "ferry"].includes(s.kind);
  const files = trip.files.filter((f) => f.segment_id === s.id);
  const plain = (t) => t.normalize("NFD").replace(/[\u0300-\u036f]/g, "").toLowerCase();
  const name = (side) => { const city = s[side + "_city_label"] || "", own = s[side + "_name"] || ""; return own && plain(own) === plain(city) ? own : city || own; };      // as it was written, accents too
  const top = h("header", null, svg(s.kind), h("b", null, moves ? [s.number, s.carrier || s.provider].filter(Boolean).join("  ") : s.kind_label), h("time", null, day(s.dep_local || s.start_date)));
  const side = (w) => h("div", null, h("b", { class: "bl-hora" }, hour(s[w === "from" ? "dep_local" : "arr_local"]) || "–"), h("strong", null, s[w + "_code"] || name(w)), s[w + "_code"] ? h("span", null, name(w)) : null);
  const middle = moves ? h("div", { class: "bl-ruta" }, side("from"), h("i", { "aria-hidden": "true" }), side("to"))
    : h("div", { class: "bl-sitio" }, h("strong", null, s.provider || s.to_name || s.label), s.address && h("span", null, s.address));
  const place = s.address || (!moves && [s.provider, name("to")].filter(Boolean).join(", "));
  const facts = h("dl", null,
    !moves && field(s.kind === "lodging" ? T.in : T.start, [day(s.dep_local || s.start_date, { bare: true }), hour(s.dep_local)].filter(Boolean).join(" ")),
    !moves && field(s.kind === "lodging" ? T.out : T.end, s.arr_local && [day(s.arr_local, { bare: true }), hour(s.arr_local)].filter(Boolean).join(" ")),
    field(T.term, s.terminal), field(T.gate, s.gate), field(T.coach, s.coach), field(T.seat, s.seat),
    field(T.ref, s.booking_ref, () => copy(s.booking_ref)), field(T.pax, (s.passengers || []).join(", ")));
  const checkin = s.checkin && !s.checkin_done && ["open", "unknown_open"].includes(s.checkin.state) && web(s.checkin_url);
  return h("article", { class: "billete", "data-kind": s.kind, "aria-label": s.label }, top, middle, facts, s.notes && h("p", null, s.notes),
    h("footer", null, ...files.map((f) => h("button", { type: "button", class: "h-btn", onclick: () => openFile(f) }, svg("pdf", 15), files.length > 1 ? f.name : s.kind === "flight" ? T.pass : T.ticket)),
      !files.length && moves && button(s.kind === "flight" ? T.addPass : T.add, () => pick({ segment: s.id })), checkin && link(checkin, T.checkin),
      place && h("a", { class: "h-btn", href: "https://www.google.com/maps/search/?api=1&query=" + encodeURIComponent(place), target: "_blank", rel: "noopener" }, T.map)));
}
async function pick(where) {
  try { const file = await addFile(where); if (file) { toast(file.name); void load(); } } catch (error) { toast(error.message); }
}
function hand(trip) {
  const now = Date.now() / 1000, left = trip.segments.filter((s) => ends(s) > now), list = left.length ? left : trip.segments.slice(-1);
  // a stay you are already in does not hide the train you are about to take
  const next = list.find((s) => s.kind !== "lodging" || s.dep_ts > now) || list[0];
  const shown = trip.segments.find((s) => s.id === chosen) || next;
  const setDone = (t, done) => send("trip_preparation_set", "/api/trip-preparations", { trip: trip.id, task: t.id, done });
  const input = h("input", { class: "h-campo", placeholder: T.newprep, "aria-label": T.newprep, maxLength: 160 });
  const dates = [day(trip.start_date, { bare: true }), day(trip.end_date, { bare: true })].filter(Boolean).join(` ${T.to} `);
  return h("aside", { class: "hy-viaje" },
    h("header", null, h("a", { href: trip.url }, h("b", null, trip.title), h("span", null, dates)), h("a", { class: "h-btn hy-cuaderno", href: "/cuaderno/" }, en ? "Notebook" : "Cuaderno")),
    shown && ticket(shown, trip),
    trip.segments.length > 1 && h("ul", { class: "hy-tramos" }, ...trip.segments.map((s) => h("li", null, h("button", { type: "button", class: "h-fila", "data-hoard-thing": `hoard://hermes/segment/${s.id}`, "aria-pressed": String(s === shown), "data-past": ends(s) <= now || null, onclick: () => { chosen = s.id; paint(); } },
      svg(s.kind, 16), h("span", { class: "h-crece" }, s.label), h("small", null, [day(s.dep_local || s.start_date), hour(s.dep_local)].filter(Boolean).join(" ")))))),
    h("section", null, h("h3", null, T.files, button(T.add, () => pick({ trip: trip.id }), "h-btn-0 h-btn-s")),
      h("ul", null, ...trip.files.map((f) => h("li", null, h("button", { type: "button", class: "h-fila", onclick: () => openFile(f) }, svg("pdf", 16), h("span", { class: "h-crece" }, f.name), h("small", null, trip.segments.find((s) => s.id === f.segment_id)?.number || "")))))),
    h("section", null, h("h3", null, T.prep), h("ul", null, ...[...trip.preparations].sort((a, b) => a.done - b.done || (a.due || "9").localeCompare(b.due || "9")).map((t) => h("li", null, h("label", { class: "h-fila" },
      h("input", { type: "checkbox", class: "h-cas", checked: t.done, onchange: (e) => { t.done = e.target.checked; void act(() => setDone(t, t.done), T.done); } }),
      h("span", { class: "h-crece" + (t.done ? " hy-hecho" : "") }, t.title), t.due && h("small", { class: !t.done && t.due < iso(new Date()) ? "hy-urge" : "" }, day(t.due)))))),
      h("form", { class: "hy-nuevo", onsubmit: (e) => { e.preventDefault(); const title = input.value.trim(); if (title) void act(() => send("trip_preparation_add", "/api/trip-preparations", { trip: trip.id, title }), T.save); } }, input, h("button", { class: "h-btn" }, T.save))),
    trip.notes && h("section", null, h("h3", null, T.notes), h("p", null, trip.notes)));
}

// ---- page
let state = null;
function paint() {
  if (!state) return;
  lead = true;
  const { data, kept } = state, ship = data.shipments, prod = data.products;
  const notes = [];
  if (kept) notes.push(h("div", { class: "h-aviso hy-red" }, h("span", { class: "h-crece" }, T.kept(new Intl.DateTimeFormat(loc, { weekday: "short", hour: "2-digit", minute: "2-digit" }).format(data.ts * 1000).replace(",", ""))), button(T.retry, () => load(), "h-btn-0 h-btn-s")));
  for (const [side, name, key] of [[ship, T.ship, "shipments"], [prod, T.prod, "products"]]) {
    if (side.state === "error") notes.push(h("div", { class: "h-aviso" }, h("span", { class: "h-crece" }, T.fail(name)), button(T.retry, () => load(), "h-btn-0 h-btn-s")));
    if (side.state === "off") notes.push(h("div", { class: "h-aviso" }, h("span", { class: "h-crece" }, T.off(name)), button(T.turn, async () => {
      await fetch("/api/modules/" + key, { method: "PUT", headers: { "Content-Type": "application/json", "X-Hoard-Request": "1" }, body: '{"enabled":true}' });
      document.dispatchEvent(new Event("hermes-modules-changed"));
    }, "h-btn-0 h-btn-s")));
  }
  const urgent = prod.offers.filter(urgentOffer), drops = prod.offers.filter((o) => !urgentOffer(o));
  const mail = (n, words, url) => n ? row({ icon: "mail", title: words(n), url, lines: [], actions: [h("a", { class: "h-btn", href: url }, T.look)] }) : null;
  const needs = [...ship.needs.filter((r) => r.reason !== "overdue").map(need), ...urgent.map(offer), ...pages.map(waiting), ...ship.needs.filter((r) => r.reason === "overdue").map(need),
    mail(ship.review.parcels, T.reviewParcels, "/shipments/#/correo"), mail(ship.review.trips, T.reviewTrips, "/shipments/#/correo?tab=viajes")].filter(Boolean);
  const list = h("div", { class: "hy-lista" }, ...notes,
    needs.length ? block(T.needs, needs) : h("p", { class: "hy-nada" }, ship.state === "off" && prod.state === "off" ? T.first : T.none),
    block(T.coming, ship.coming.map(parcel).filter(Boolean), ship.closed ? h("a", { class: "hy-mas", href: "/shipments/#/historial?ver=closed" }, T.closed(ship.closed)) : null), block(T.offers, drops.map(offer).filter(Boolean)),
    block(T.trips, ship.trips.map((t) => row({ uri: `hoard://hermes/trip/${t.id}`, icon: "trip", title: t.title, url: t.url, lines: [], side: day(t.start_date, { bare: true }) }))));
  const near = ship.trip && (ship.trip.status === "ongoing" || ship.trip.days_to_go <= 1);
  const typing = out.contains(document.activeElement) && document.activeElement.matches("input:not([type=checkbox])") && document.activeElement.value;
  if (typing) return;                                       // a refresh never takes away what is being typed
  out.replaceChildren(h("div", { class: "hy" + (ship.trip ? " hy-con-viaje" : "") + (near ? " hy-cerca" : "") }, list, ship.trip && hand(ship.trip)));
}
function prime(trip) {                                      // keep what the trip needs before leaving home
  if (!trip || !navigator.serviceWorker?.controller) return;
  for (const f of trip.files) { void fetch(f.url).catch(() => {}); for (let n = 0; n < Math.min(f.pages || 0, 6); n += 1) void fetch(`${f.url}/page/${n}`).catch(() => {}); }
  const ask = (name, args) => fetch("/shipments/api/ui/call", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ name, arguments: args }) }).catch(() => {});
  void ask("trip_get", { trip: trip.id });
  void ask("trip_expenses", { trip: trip.id });
  void fetch("/shipments/api/dashboard").catch(() => {});
}
let primed = "";
async function load() {
  void notebook();
  try {
    state = await board();
    if (!state.kept) gone.clear();
    try { localStorage.setItem("hermes-board", JSON.stringify(state.data)); } catch { /* the worker keeps it too */ }
    const mark = JSON.stringify(state.data.shipments.trip);
    if (!state.kept && mark !== primed) { primed = mark; prime(state.data.shipments.trip); }
  } catch {
    if (!state) out.replaceChildren(h("div", { class: "h-vacio" }, h("b", null, T.fail("Hermes")), button(T.retry, () => load())));
    else state.kept = state.kept || state.data.ts;
  }
  paint();
}
try {
  const old = JSON.parse(localStorage.getItem("hermes-board"));
  if (old?.shipments?.needs) { state = { data: old, kept: 0 }; counts(old); paint(); }
} catch { /* first visit */ }
if (!state) out.replaceChildren(h("div", { class: "hy" }, h("div", { class: "hy-lista hy-espera", "aria-busy": "true" }, ...Array.from({ length: 6 }, () => h("div", { class: "hy-hueco" }, h("i", { class: "h-esq" }), h("i", { class: "h-esq" }))))));
void load();
for (const name of ["hermes-modules-changed", "hermes-preparation-changed", "hermes-outbox-sent"]) document.addEventListener(name, () => void load());
addEventListener("online", () => void load());
addEventListener("offline", () => { reach(false); void load(); });
addEventListener("pageshow", (e) => { if (e.persisted) void load(); });
document.addEventListener("visibilitychange", () => { if (!document.hidden) void load(); });
setInterval(() => { if (!document.hidden) void load(); }, 60000);

// ---- views of this page: one at a time
function view() {
  const wanted = location.hash.slice(1).split("?")[0], known = [...document.querySelectorAll("[data-view]")];
  const module = ["products", "shipments"].includes(wanted) ? "funciones" : wanted === "today" ? "" : wanted;
  const now = known.some((s) => s.dataset.view === module) ? module : "";
  for (const s of known) if (["", "search", "funciones"].includes(s.dataset.view)) s.hidden = s.dataset.view !== now;
  if (now === "search") document.querySelector("#hermes-search-input").focus();
  scrollTo(0, 0);
}
addEventListener("hashchange", view);
view();
