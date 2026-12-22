// What Hermes puts inside the family's gestures: its own actions and its search in Ctrl K, over whatever is selected.
import { tool } from "./outbox.js";

const said = (es, en) => ({ es, en });
const every = (kind) => (things) => things.length > 0 && things.every((x) => x.app === "hermes" && x.kind === kind);
const none = (things) => !things.length;
function changed() {
  document.dispatchEvent(new Event("hermes-modules-changed"));
  for (const name of ["phileas:refresh", "tantalus:copilot-updated"]) window.dispatchEvent(new Event(name));
}
const toast = (text, extra) => window.hoardGestures?.toast?.(text, extra);
const all = (module, name, args, done, undo) => async (things) => {
  for (const x of things) {
    const result = await tool(module, name, args(x));
    if (result.queued) { toast(said("Se enviará cuando haya red", "It will go out when there is network")); return; }
  }
  changed();
  toast(done, undo && { actions: [{ title: said("Deshacer", "Undo"), run: async () => { for (const x of things) await tool(module, undo, args(x)); changed(); } }] });
};
const go = (address) => () => { location.assign(address); };

window.hoardGestures = Object.assign(window.hoardGestures || {}, {
  ctrlK: true,
  actions: [
    { id: "received", title: said("Marcar recibido", "Mark as received"), icon: "ok", keywords: "entregado recogido delivered collected", when: every("shipment"),
      run: all("shipments", "shipment_received", (x) => ({ shipment: x.id }), said("Recibido", "Received"), "shipment_reopen") },
    { id: "check", title: said("Comprobar el envío ahora", "Check the parcel now"), icon: "play", when: every("shipment"),
      run: all("shipments", "shipment_refresh", (x) => ({ shipment: x.id }), said("Comprobado", "Checked")) },
    { id: "checkin", title: said("Facturación hecha", "Check-in done"), icon: "ok", keywords: "check-in embarque", when: every("segment"),
      run: all("shipments", "checkin_done", (x) => ({ segment: x.id }), said("Hecho", "Done")) },
    { id: "price", title: said("Mirar el precio ahora", "Check the price now"), icon: "play", keywords: "existencias stock", when: every("target"),
      run: all("products", "target_check", (x) => ({ target_id: x.id }), said("Comprobado", "Checked")) },
    { id: "watch", title: said("Comprobar el vigilante ahora", "Run the watcher now"), icon: "play", when: every("watcher"),
      run: all("products", "watcher_run", (x) => ({ watcher_id: x.id }), said("Comprobado", "Checked")) },
    { id: "mail", title: said("Leer el correo ahora", "Read the mail now"), icon: "play", keywords: "envíos reservas pedidos", when: none,
      run: async () => { await tool("shipments", "mail_scan", {}); changed(); toast(said("Correo leído", "Mail read")); } },
    { id: "new-watcher", title: said("Vigilar un producto", "Watch a product"), icon: "plus", keywords: "reposición precio restock", when: none, run: go("/products/#/watchers/new") },
    { id: "compare", title: said("Comparar ofertas", "Compare offers"), icon: "search", keywords: "precio entrega", when: none, run: go("/products/#/compare") },
    { id: "notebook", title: said("Escribir en el cuaderno", "Write in the notebook"), icon: "note", keywords: "viaje diario nota foto voz trip diary", when: none, run: go("/cuaderno/?do=escribir") },
  ],
});

const english = () => document.documentElement.lang === "en";
function provide() {
  const kit = window.hoardGestures;
  if (!kit?.provide || kit.hermesReady) return;
  kit.hermesReady = true;
  kit.provide("hermes-places", (text) => !text.trim() ? [] : [...document.querySelectorAll(".hs-lado a.h-fila")].map((link) => ({
    group: said("Ir a", "Go to"), title: link.querySelector(".h-crece").textContent, icon: "app", run: () => link.click() })));
  kit.provide("hermes-records", async (text, things, signal) => {
    if (text.trim().length < 2) return [];
    const answer = await fetch("/api/search?" + new URLSearchParams({ query: text.trim() }), { signal }).then((r) => r.ok ? r.json() : { items: [] }).catch(() => ({ items: [] }));
    const names = { shipment: ["Envío", "Shipment"], trip: ["Viaje", "Trip"], segment: ["Reserva", "Booking"], target: ["Producto", "Product"], watcher: ["Vigilante", "Watcher"] };
    return (answer.items || []).slice(0, 12).map((r) => ({ group: said("En Hermes", "In Hermes"), title: r.title, detail: names[r.kind]?.[english() ? 1 : 0] || "", always: true,
      icon: { shipment: "product", trip: "place", segment: "deadline", target: "product", watcher: "table" }[r.kind], run: go(r.url) }));
  });
}
provide();
document.addEventListener("hoard-gestures", provide);

document.querySelector(".hs-buscar")?.addEventListener("click", (event) => {
  if (!window.hoardGestures?.palette || event.ctrlKey || event.metaKey || matchMedia("(max-width: 760px)").matches) return;      // a phone keeps the search page
  event.preventDefault();
  window.hoardGestures.palette({});
});
