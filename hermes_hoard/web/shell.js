// Marks where you are in the shared frame, translates it, keeps its counters and registers the offline worker.
import { waiting } from "./outbox.js";
import { rootLanguage } from "./module-actions.js";

const root = document.documentElement;
const lang = rootLanguage();
const $ = (q) => document.querySelector(q);
const $$ = (q) => [...document.querySelectorAll(q)];

if (lang === "en") {
  for (const n of $$("[data-en]")) n.textContent = n.dataset.en;
  for (const n of $$("[data-en-label]")) n.setAttribute("aria-label", n.dataset.enLabel);
}
for (const n of $$(".hs-top [aria-label]")) n.title = n.getAttribute("aria-label");

// ---- where am I
const place = (address) => {
  const url = new URL(address, location.origin);
  return (url.pathname + url.hash.split("?")[0]).replace(/\/?#\/?$/, "/").replace("/#/", "#/");
};
const PARENTS = [[/^\/shipments#\/envio\/.*/, "/shipments/"], [/^\/shipments#\/(viaje|tramo)\/.*/, "/shipments#/viajes"], [/^\/products#\/target\/.*/, "/products#/watchers"],
  [/^\/products#\/([a-z]+)\/.*/, "/products#/$1"], [/^\/(#(today|search|hoy).*)?$/, "/"]];
function mark() {
  let here = place(location.href);
  for (const [rule, to] of PARENTS) if (rule.test(here)) { here = here.replace(rule, to); break; }
  let title = "";
  for (const link of $$(".hs-lado a.h-fila:not(.hs-hub)")) {
    const on = place(link.href) === here;
    if (on) { link.setAttribute("aria-current", "true"); title = link.querySelector(".h-crece").textContent; } else link.removeAttribute("aria-current");
  }
  const area = here.startsWith("/products") ? 3 : /viaje|preparations/.test(here) ? 2 : here === "/" || here.startsWith("/#funciones") ? 0 : 1;
  $$(".hs-pie a").forEach((link, i) => i === area ? link.setAttribute("aria-current", "true") : link.removeAttribute("aria-current"));
  if (location.hash.startsWith("#search")) title = lang === "en" ? "Search" : "Buscar";
  $(".hs-donde").textContent = title || "Hermes";
  document.body.classList.remove("hs-abierto");
  $(".hs-menu").setAttribute("aria-expanded", "false");
}
addEventListener("hashchange", mark);
mark();

$(".hs-menu").onclick = () => {
  const open = document.body.classList.toggle("hs-abierto");
  $(".hs-menu").setAttribute("aria-expanded", String(open));
  if (open) $(".hs-lado [aria-current]")?.focus();
};
addEventListener("keydown", (e) => { if (e.key === "Escape") document.body.classList.remove("hs-abierto"); });
$(".hs-lado").addEventListener("click", (e) => { if (e.target.closest("a")) document.body.classList.remove("hs-abierto"); });
$(".hs-tema").onclick = () => {
  const light = root.dataset.theme !== "light";
  if (light) root.dataset.theme = "light"; else delete root.dataset.theme;
  try { localStorage.setItem("hoard-theme", light ? "light" : "dark"); } catch { /* the choice lasts this visit */ }
  colour();
};
function colour() {
  let meta = document.querySelector('meta[name="theme-color"]');
  if (!meta) { meta = document.createElement("meta"); meta.name = "theme-color"; document.head.append(meta); }
  meta.content = root.dataset.theme === "light" ? "#f3f4f2" : "#2a2a29";
}
colour();
if (["127.0.0.1", "localhost"].includes(location.hostname)) $(".hs-hub").hidden = false;
addEventListener("pointermove", (e) => {
  const button = e.target.closest?.(".h-btn, .btn");
  if (button) button.style.setProperty("--x", e.clientX - button.getBoundingClientRect().x + "px");
}, { passive: true });

// ---- counters and network
const said = lang === "en"
  ? { off: "No network", queue: (n) => n === 1 ? "1 change waiting" : `${n} changes waiting`, lost: "This could not be saved", idle: "it is off", ok: "OK" }
  : { off: "Sin red", queue: (n) => n === 1 ? "1 cambio por enviar" : `${n} cambios por enviar`, lost: "Esto no se ha podido guardar", idle: "está apagado", ok: "Vale" };
const DONE = { shipment_received: ["Recibido", "Received"], shipment_reopen: ["Volver a seguir", "Follow again"], checkin_done: ["Check-in hecho", "Check-in done"],
  events_mark_seen: ["Visto", "Seen"], trip_preparation_set: ["Preparativo", "Preparation"], trip_update: ["Cambio del viaje", "Trip change"] };
let reachable = true;
function network() {
  const node = $(".hs-red"), n = waiting();
  node.hidden = reachable && !n;
  node.textContent = [reachable ? "" : said.off, n ? said.queue(n) : ""].filter(Boolean).join(", ");
}
export function counts(board) {
  const all = { ...board.counts, review: (board.shipments.review?.parcels || 0) + (board.shipments.review?.trips || 0) };
  for (const node of $$("[data-count]")) {
    const n = all[node.dataset.count] || 0;
    node.hidden = !n;
    node.textContent = n > 99 ? "99+" : n;
  }
}
export function reach(ok) { reachable = ok; network(); }
let loading = null;
export function board() {
  loading ||= (async () => {
    try {
      const response = await fetch("/api/today/board");
      if (!response.ok) throw new Error(String(response.status));
      const kept = Number(response.headers.get("X-Hermes-Kept")) || 0;
      const data = await response.json();
      reach(!kept);
      counts(data);
      return { data, kept };
    } catch (error) { reach(false); throw error; } finally { loading = null; }
  })();
  return loading;
}
for (const name of ["online", "offline"]) addEventListener(name, () => { if (location.pathname !== "/") void board().catch(() => {}); });
document.addEventListener("hermes-outbox", network);
// What was done without a network and the app refuses later stays on screen until it is read: this window may be behind another.
document.addEventListener("hermes-outbox-refused", ({ detail }) => {
  document.querySelector(".hs-perdido")?.remove();
  const node = document.createElement("div"), text = document.createElement("span"), ok = document.createElement("button");
  node.className = "h-toast h-suelto hy-toast hs-perdido";
  node.setAttribute("role", "alert");
  text.textContent = `${said.lost}: ` + detail.refused.slice(0, 3).map(({ name, why }) => `${DONE[name]?.[lang === "en" ? 1 : 0] || name} (${why === "module_disabled" ? said.idle : why.replace(/\.$/, "")})`).join("; ")
    + (detail.refused.length > 3 ? ` +${detail.refused.length - 3}` : "") + ".";
  ok.className = "h-btn h-btn-0 h-btn-s";
  ok.type = "button";
  ok.textContent = said.ok;
  ok.onclick = () => node.remove();
  node.append(text, ok);
  document.body.append(node);
});
network();
if (location.pathname !== "/") {
  void board().catch(() => {});
  setInterval(() => { if (!document.hidden) void board().catch(() => {}); }, 120000);
}

if ("serviceWorker" in navigator && (location.protocol === "https:" || ["localhost", "127.0.0.1"].includes(location.hostname))) {
  addEventListener("load", () => {
    const own = location.pathname.match(/^\/(shipments|products)\//)?.[0] || "/";
    navigator.serviceWorker.register(own + "sw.js", { scope: own }).catch(() => {});
    if (own !== "/") navigator.serviceWorker.register("/sw.js", { scope: "/" }).catch(() => {});
  }, { once: true });
}
