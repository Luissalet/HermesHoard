// The notebook to look at: the day as it is left, its page, and the book. What has not been sent yet is drawn from this phone.
import { en, h, toast, push, status, clock, photos } from "./captura.js";

const loc = en ? "en-GB" : "es-ES";
const T = en ? {
  empty: "Nothing yet this day", emptyToday: "Leave the first thing here below", retry: "Retry", away: "Not opened on this phone yet: it needs the network once", play: "Listen", pause: "Pause", hearing: "Not written yet",
  failed: "It could not be written. Listen to it and write it", edit: "Correct", save: "Save", cancel: "Cancel", del: "Delete", deleted: "Deleted", undo: "Undo", star: "In the page", starred: "Always in the page", place: "Place", time: "Time", more: "More",
  queue: "To send", queueNone: "Everything is at home", sendNow: "Send now", copy: "Keep a copy on the phone", originals: "Originals", always: "Always", wifi: "With wifi", places: "Keep the place", settings: "Settings", theme: "Light or dark", hermes: "Open Hermes", files: "Choose files",
  waiting: "Waiting", problem: "Could not be sent", ahead: "Light copy sent", book: "Book", name: "Name of the notebook", asWritten: "as it was heard", share: "Share", close: "Close", out: "Left out of the page", putOut: "Leave out of the page", putIn: "Back in the page", noplace: "Without a place", removePlace: "Remove the place",
  photo: "Photo", bookings: "Bookings", today: "today", yesterday: "yesterday", sent: "Up to date", tail: "Tailscale has to be on for this phone to reach home",
} : {
  empty: "Nada de este día", emptyToday: "Deja aquí abajo lo primero", retry: "Reintentar", away: "Aún no se ha abierto en este teléfono: hace falta red una vez", play: "Escuchar", pause: "Pausa", hearing: "Aún sin escribir",
  failed: "No se ha podido escribir. Escúchala y escríbela", edit: "Corregir", save: "Guardar", cancel: "Cancelar", del: "Eliminar", deleted: "Eliminado", undo: "Deshacer", star: "En la página", starred: "Siempre en la página", place: "Lugar", time: "Hora", more: "Más",
  queue: "Por subir", queueNone: "Todo está en casa", sendNow: "Subir ahora", copy: "Guardar una copia en el teléfono", originals: "Originales", always: "Siempre", wifi: "Con wifi", places: "Guardar el lugar", settings: "Ajustes", theme: "Claro u oscuro", hermes: "Abrir Hermes", files: "Elegir archivos",
  waiting: "En espera", problem: "No se ha podido subir", ahead: "Subida la copia ligera", book: "Libro", name: "Nombre del cuaderno", asWritten: "tal como se oyó", share: "Compartir", close: "Cerrar", out: "Fuera de la página", putOut: "Dejar fuera de la página", putIn: "Volver a la página", noplace: "Sin lugar", removePlace: "Quitar el lugar",
  photo: "Foto", bookings: "Reservas", today: "hoy", yesterday: "ayer", sent: "Al día", tail: "Este teléfono necesita Tailscale encendido para llegar a casa",
};
export { T, loc };
const main = document.getElementById("cu"), title = document.querySelector(".cu-titulo"), back = document.querySelector(".cu-atras");
export const svg = (d, size = 20) => { const s = document.createElementNS("http://www.w3.org/2000/svg", "svg"); for (const [k, v] of Object.entries({ viewBox: "0 0 24 24", width: size, height: size, "aria-hidden": "true" })) s.setAttribute(k, v); const p = document.createElementNS(s.namespaceURI, "path"); p.setAttribute("d", d); s.append(p); return s; };
export const I = { play: "M8 5.500v13l10.500-6.500z", pause: "M8 6v12M16 6v12", star: "M12 4.500l2.300 4.900 5.200.7-3.800 3.700.9 5.300-4.600-2.500-4.600 2.500.9-5.300L4.500 10.100l5.200-.7z", plane: "M4 19.500h16M5 13l2.200.6 3-2.400-4.400-4.600 1.900-.5 6 3 3.600-2.800c1-.7 2.400-.3 2.600.4.2.8-.4 1.500-1.400 2L7.300 16z",
  train: "M7 4h10v12H7zM7 10h10M9 16l-2 4M15 16l2 4", bus: "M5 5h14v11H5zM5 11h14M8 16v3M16 16v3", ferry: "M4 14h16l-2 5H6zM7 14V8h10v6M12 4v4", car: "M4 16v-4l2-5h12l2 5v4zM4 12h16M7 16v2M17 16v2", lodging: "M4 6v13M4 15h16v4M20 15v-3a3 3 0 0 0-3-3H9v6", event: "M5 6h14v4a2 2 0 0 0 0 4v4H5v-4a2 2 0 0 0 0-4z" };

export async function api(path, init) {
  const response = await fetch("/api/journal/" + path, init && { ...init, headers: { "Content-Type": "application/json", "X-Hoard-Request": "1" }, body: init.body && JSON.stringify(init.body) });
  const data = await response.json().catch(() => ({}));
  if (!response.ok) throw Object.assign(new Error(data.detail?.message || data.detail?.code || data.detail || data.error || "HTTP " + response.status), { status: response.status });
  return data;
}
export const longDay = (day) => new Intl.DateTimeFormat(loc, { weekday: "long", day: "numeric", month: "long" }).format(new Date(day + "T12:00:00")).replace(",", "");
const shortDay = (day) => { const d = new Date(day + "T12:00:00"); return [new Intl.DateTimeFormat(loc, { weekday: "short" }).format(d).replace(".", ""), String(d.getDate())]; };

// ---- what there is: the server's answer, or the last one, plus what is still here
export let state = null;
const today = () => Cola.dayOf(Cola.wall(new Date()));
let day = today();
let shown = null;                                                  // the day on screen, as the server knows it
const urls = new Map();
export async function localImage(id, part = "thumb") {
  const key = id + "/" + part;
  if (!urls.has(key)) { const blob = await Cola.blob(id, part); if (!blob) return ""; urls.set(key, URL.createObjectURL(blob)); }
  return urls.get(key);
}
async function mine() {
  const rows = await Cola.all();
  return rows.map((i) => ({ local: true, id: i.id, kind: i.meta.kind, day: Cola.dayOf(i.meta.local), when: i.meta.local, text: i.meta.text || "", seconds: i.meta.seconds, peaks: i.meta.peaks || [],
    width: i.width, height: i.height, state: i.state, problem: i.problem, reducedSent: i.reducedSent, size: i.size, place: "", lat: i.meta.lat, lon: i.meta.lon, name: i.meta.name, heard: { state: "waiting" } }));
}
async function entries() {
  const own = await mine(), known = new Map((shown?.day === day ? shown.entries : []).map((e) => [e.id, { ...e, when: e.local, local: false }]));
  for (const e of own) {
    if (e.day !== day) continue;
    const there = known.get(e.id);
    if (there) { if (e.state !== "sent") Object.assign(there, { waiting: true, problem: e.problem }); } else if (e.state !== "sent" || !shown || shown.day !== day || shown.kept) known.set(e.id, { ...e, waiting: e.state !== "sent" });
  }
  return [...known.values()].sort((a, b) => a.when.localeCompare(b.when));
}
export async function load() {
  try {
    const response = await fetch("/api/journal/state");
    if (!response.ok) throw new Error();
    state = await response.json();
  } catch { /* the days on this phone are drawn all the same */ }
}
async function loadDay() {
  try {
    const response = await fetch("/api/journal/days/" + day);
    if (!response.ok) throw new Error();
    shown = { ...await response.json(), kept: Number(response.headers.get("X-Kept")) || 0 };
  } catch { if (shown?.day !== day) shown = null; }
}

// ---- drawing the day
let sound = null;
export function player(e) {
  const seconds = e.seconds || 0, peaks = e.peaks?.length ? e.peaks : Array(60).fill(.12);
  const bars = h("span", { class: "cu-barras", "aria-hidden": "true" }, ...Array.from({ length: 60 }, (_, i) => h("i", { style: { "--a": Math.max(.08, peaks[Math.floor(i * peaks.length / 60)] || 0).toFixed(2) } })));
  const time = h("small", null, clock(seconds));
  const button = h("button", { type: "button", class: "h-btn h-btn-i cu-oir", "aria-label": T.play, onclick: async () => {
    if (sound?.id === e.id && !sound.audio.paused) { sound.audio.pause(); return; }
    if (sound?.id !== e.id) {
      sound?.audio.pause();
      const audio = new Audio(e.file || await localImage(e.id, "original"));
      sound = { id: e.id, audio };
      const drawn = () => { const part = audio.currentTime / (Number.isFinite(audio.duration) && audio.duration || seconds || 1); [...bars.children].forEach((b, i) => b.classList.toggle("on", i / 60 < part)); time.textContent = clock(audio.paused && !audio.currentTime ? seconds : audio.currentTime); };
      audio.ontimeupdate = drawn;
      audio.onplay = () => { button.replaceChildren(svg(I.pause)); button.setAttribute("aria-label", T.pause); };
      audio.onpause = () => { button.replaceChildren(svg(I.play)); button.setAttribute("aria-label", T.play); };
      audio.onended = () => { audio.currentTime = 0; drawn(); };
      audio.onerror = () => toast(T.away);
    }
    await sound.audio.play().catch(() => {});
  } }, svg(I.play));
  return h("div", { class: "cu-audio" }, button, bars, time);
}
function photoTile(e) {
  const ratio = e.width && e.height ? Math.max(.6, Math.min(2, e.width / e.height)) : 1;
  const img = h("img", { alt: e.name || T.photo, loading: "lazy", decoding: "async" });
  if (e.image) img.src = e.image + "&w=640"; else void localImage(e.id).then((src) => { if (src) img.src = src; else tile.classList.add("sin"); });
  if (e.image && e.readable === false) img.removeAttribute("src");
  const tile = h("button", { type: "button", class: "cu-foto" + (e.waiting ? " cu-pend" : "") + (e.aside ? " cu-fuera" : ""), style: { "--r": ratio.toFixed(3) }, "data-id": e.id, "data-hoard-thing": e.uri, "aria-label": `${T.photo} ${e.when.slice(11, 16)}`, onclick: () => detail(e) }, img, e.star && h("i", { class: "cu-estrella" }, svg(I.star, 14)));
  return tile;
}
function words(e) {
  if (e.kind === "text") return h("p", { class: "h-lee", "data-look": "content" }, e.text);
  if (e.text) return h("p", { class: "h-lee", "data-look": "content" }, e.text);
  return h("p", { class: "cu-sin" }, e.heard?.state === "failed" ? T.failed : T.hearing);
}
async function drawDay() {
  const rows = await entries(), out = [];
  if (location.hash.length > 2) return;
  title.textContent = state?.book?.title || "Cuaderno";
  const days = [...new Set([...(state?.days || []).map((d) => d.day), ...(await mine()).map((e) => e.day), today()])].sort();
  if (days.length > 1) out.push(h("nav", { class: "cu-dias", "aria-label": en ? "Days" : "Días" }, ...days.map((d) => { const [week, number] = shortDay(d), info = state?.days?.find((x) => x.day === d);
    return h("button", { type: "button", "aria-current": d === day ? "true" : null, "aria-label": longDay(d), class: info?.page?.state === "proposed" ? "lista" : "", onclick: () => go(d) }, h("small", null, week), h("b", null, number)); })));
  const extra = document.createElement("div");
  extra.className = "cu-pagina-lin";
  out.push(extra);
  for (const hook of dayHooks) hook(extra, day, shown?.day === day ? shown : null);
  const bookings = shown?.day === day ? shown.bookings : [];
  if (bookings.length) out.push(h("ul", { class: "cu-reservas", "aria-label": T.bookings }, ...bookings.map((b) => h("li", null, svg(I[b.kind === "flight" ? "plane" : b.kind] || I.event, 18), h("b", null, b.title), h("span", null, b.lines.join(en ? " to " : " a "))))));
  if (!rows.length) out.push(h("div", { class: "h-vacio cu-vacio" }, h("b", null, T.empty), day === today() && h("span", null, T.emptyToday)));
  // photos left close together make one group; what was said goes in its place in time
  let group = null;
  for (const e of rows) {
    if (e.kind === "photo") {
      if (group && Math.abs(new Date(e.when) - group.last) < 45 * 60000) { group.box.append(photoTile(e)); group.last = new Date(e.when); continue; }
      group = { last: new Date(e.when), box: h("div", { class: "cu-fotos" }, photoTile(e)) };
      out.push(h("article", { class: "cu-cosa" }, h("time", null, e.when.slice(11, 16)), h("div", null, e.place && h("small", { class: "cu-sitio" }, e.place), group.box)));
      continue;
    }
    group = null;
    out.push(h("article", { class: "cu-cosa" + (e.waiting ? " cu-pend" : "") + (e.aside ? " cu-fuera" : ""), "data-id": e.id, tabIndex: 0, "data-hoard-thing": e.uri, onclick: (event) => { if (!event.target.closest(".cu-audio")) void detail(e); }, onkeydown: (event) => { if (event.key === "Enter" && event.target === event.currentTarget) void detail(e); } },
      h("time", null, e.when.slice(11, 16)), h("div", null, e.place && h("small", { class: "cu-sitio" }, e.place), e.kind === "voice" && player(e), e.kind === "video" && h("p", { class: "cu-sin" }, "Vídeo ", e.name), e.kind !== "video" && words(e))));
  }
  const near = innerHeight + scrollY > document.documentElement.scrollHeight - 160;
  main.className = "cu-centro";
  main.replaceChildren(...out);
  main.querySelector(".cu-dias [aria-current]")?.scrollIntoView({ inline: "center", block: "nearest" });
  if (near && day === today() && rows.length) scrollTo(0, document.documentElement.scrollHeight);
}
export const dayHooks = [];
let painting = 0;
export function paint(ms = 60) { clearTimeout(painting); painting = setTimeout(() => { if (sheet.hidden) void route(false); }, ms); }
async function go(to) { day = to; scrollTo(0, 0); await drawDay(); await loadDay(); await drawDay(); }
export const goDay = go;

// ---- one thing: look, correct, take out, delete
const sheet = document.getElementById("cu-hoja");
let leave = null;
export function openSheet(...kids) {
  leave = document.activeElement;
  sheet.replaceChildren(...kids.filter(Boolean));
  sheet.hidden = false;
  document.body.classList.add("cu-tapado");
  if (!history.state?.sheet) history.pushState({ sheet: true }, "");
  sheet.scrollTop = 0;
  sheet.querySelector("[data-first],button")?.focus({ preventScroll: true });
}
export function closeSheet(fromBack = false) {
  if (sheet.hidden) return;
  sheet.hidden = true;
  sheet.replaceChildren();
  document.body.classList.remove("cu-tapado");
  if (!fromBack && history.state?.sheet) history.back();
  leave?.focus?.({ preventScroll: true });
  paint(0);
}
addEventListener("popstate", () => closeSheet(true));
addEventListener("keydown", (e) => { if (e.key === "Escape" && !sheet.hidden) closeSheet(); });
export const head = (text) => h("header", null, h("b", { class: "h-crece" }, text), h("button", { type: "button", class: "h-btn h-btn-0", onclick: () => closeSheet() }, T.close));

async function change(e, body) {
  const item = await Cola.get(e.id);
  if (item && item.state !== "sent") {                             // still here: it leaves already corrected
    const { local, star, aside, deleted, ...rest } = body;
    if (deleted) { await Cola.remove(e.id); return; }
    if (Object.keys(rest).length || local) await Cola.edit(e.id, { ...rest, ...(local ? { local, time_from: "person" } : {}) });
    void push();
    return;
  }
  await api("entries/" + e.id, { method: "PATCH", body });
}
async function detail(e) {
  const body = h("div", { class: "cu-det" });
  const act = (run, said, undo) => async () => {
    try { await run(); if (said) toast(said, undo && { title: T.undo, run: async () => { await undo(); await loadDay(); paint(0); } }); closeSheet(); await loadDay(); paint(0); } catch (error) { toast(error.message); }
  };
  if (e.kind === "photo") {
    const img = h("img", { alt: e.name || T.photo });
    img.src = e.image ? e.image + "&w=1280" : await localImage(e.id, "original") || await localImage(e.id);
    img.onerror = async () => { img.onerror = null; img.src = await localImage(e.id) || (e.image ? e.image + "&w=640" : ""); };
    body.append(img);
  }
  if (e.kind === "voice") body.append(player(e));
  if (e.kind === "video") body.append(h("video", { src: e.file || await localImage(e.id, "original"), controls: true, playsInline: true }));
  const text = h("textarea", { class: "cu-texto h-lee", rows: e.kind === "photo" ? 2 : 5, value: e.text, placeholder: e.kind === "photo" ? (en ? "Caption" : "Pie de foto") : "", "aria-label": T.edit });
  const place = h("input", { class: "h-campo", value: e.place || "", placeholder: e.lat != null ? `${(+e.lat).toFixed(4)}, ${(+e.lon).toFixed(4)}` : T.noplace, "aria-label": T.place });
  const time = h("input", { class: "h-campo", type: "time", value: e.when.slice(11, 16), "aria-label": T.time });
  body.append(text, h("div", { class: "cu-campos" }, h("label", { class: "h-dato" }, h("span", null, T.time), time), h("label", { class: "h-dato" }, h("span", null, T.place), place)));
  if (e.heard?.text && e.heard.text !== e.text) body.append(h("p", { class: "cu-oido" }, `«${e.heard.text}» `, h("small", null, T.asWritten)));
  const save = act(async () => {
    const fields = {};
    if (text.value.trim() !== (e.text || "").trim()) fields.text = text.value.trim();
    if (place.value.trim() !== (e.place || "")) fields.place = place.value.trim();
    if (time.value && time.value !== e.when.slice(11, 16)) fields.local = e.when.slice(0, 11) + time.value + ":00";
    if (Object.keys(fields).length) await change(e, fields);
  });
  const there = !e.waiting;
  openSheet(head(`${longDay(e.day)}, ${e.when.slice(11, 16)}`), body, h("footer", null,
    h("button", { type: "button", class: "h-btn h-btn-1", onclick: save }, T.save),
    there && h("button", { type: "button", class: "h-btn", onclick: act(() => change(e, { aside: !e.aside }), e.aside ? T.putIn : T.out, () => change(e, { aside: Boolean(e.aside) })) }, e.aside ? T.putIn : T.putOut),
    there && e.kind === "photo" && h("button", { type: "button", class: "h-btn", "aria-pressed": String(Boolean(e.star)), onclick: act(() => change(e, { star: !e.star })) }, svg(I.star, 16), T.starred),
    e.lat != null && h("button", { type: "button", class: "h-btn", onclick: act(() => change(e, { lat: null, lon: null })) }, T.removePlace),
    h("button", { type: "button", class: "h-btn h-btn-x", onclick: act(() => change(e, { deleted: true }), T.deleted, there ? () => change(e, { deleted: false }) : null) }, T.del)));
}

// ---- what is left to send, settings
const megas = (n) => n > 1e6 ? `${(n / 1048576).toLocaleString(loc, { maximumFractionDigits: 1 })} MB` : `${Math.max(1, Math.round(n / 1024))} KB`;
async function queue() {
  const rows = (await mine()).filter((e) => e.state !== "sent"), list = h("ul", { class: "cu-cola" });
  for (const e of rows) {
    const img = e.kind === "photo" ? h("img", { alt: "" }) : svg(e.kind === "voice" ? I.play : "M5 19l1-4L16 5l3 3L9 18z", 22);
    if (e.kind === "photo") void localImage(e.id).then((src) => { if (src) img.src = src; });
    list.append(h("li", null, img, h("span", { class: "h-crece" }, h("b", null, e.kind === "text" ? e.text.slice(0, 60) : e.name || (e.kind === "voice" ? clock(e.seconds || 0) : "")), h("small", { class: e.problem ? "cu-mal" : "" }, e.problem ? `${T.problem}: ${e.problem}` : e.reducedSent ? T.ahead : T.waiting)), h("small", null, e.size ? megas(e.size) : "")));
  }
  const originals = await Cola.setting("originals") === "always";
  const pick = (value) => h("button", { type: "button", "aria-pressed": String(originals === value), onclick: async (ev) => { await Cola.setting("originals", value ? "always" : "wifi"); for (const b of ev.target.parentNode.children) b.setAttribute("aria-pressed", String(b === ev.target)); void push(); } }, value ? T.always : T.wifi);
  openSheet(head(rows.length ? T.queue : T.queueNone), rows.length ? h("p", { class: "cu-sin" }, T.tail) : null, list, h("div", { class: "h-dato cu-aj" }, h("span", null, T.originals), h("div", { class: "h-seg", role: "group", "aria-label": T.originals }, pick(false), pick(true))),
    h("footer", null, rows.length ? h("button", { type: "button", class: "h-btn h-btn-1", onclick: () => { void push(); closeSheet(); } }, T.sendNow) : null, rows.length ? h("button", { type: "button", class: "h-btn", onclick: saveCopy }, T.copy) : null));
}
// The way out if home cannot be reached for days: the files, to the phone's own folder.
async function saveCopy() {
  const rows = (await Cola.all()).filter((i) => i.state !== "sent"), files = [];
  for (const i of rows) {
    const blob = i.meta.kind === "text" ? new Blob([i.meta.text], { type: "text/plain" }) : await Cola.blob(i.id, "original");
    if (blob) files.push(new File([blob], i.meta.name || i.meta.local.replace(/:/g, "-") + ({ "audio/webm": ".webm", "audio/mp4": ".m4a", "text/plain": ".txt", "image/jpeg": ".jpg" }[blob.type] || ""), { type: blob.type }));
  }
  for (const file of files) { const link = h("a", { href: URL.createObjectURL(file), download: file.name }); document.body.append(link); link.click(); link.remove(); await new Promise((r) => setTimeout(r, 400)); }
}
document.getElementById("cu-estado").onclick = () => void queue();
export const menuHooks = [];
document.getElementById("cu-mas").onclick = async () => {
  const places = await Cola.setting("places") === true;
  const toggle = h("input", { type: "checkbox", class: "h-int", checked: places, "aria-label": T.places, onchange: async (e) => {
    await Cola.setting("places", e.target.checked);
    if (e.target.checked) navigator.geolocation?.getCurrentPosition(() => {}, () => {});
  } });
  const name = h("input", { class: "h-campo", value: state?.book?.title || "", "aria-label": T.name, disabled: !state?.book });
  name.onchange = async () => { if (name.value.trim() && state?.book) { try { await api("books/" + state.book.id, { method: "PATCH", body: { title: name.value.trim() } }); await load(); toast(T.save); } catch (error) { toast(error.message); } } };
  const row = (text, run) => h("button", { type: "button", class: "h-fila", onclick: run }, h("span", { class: "h-crece" }, text));
  openSheet(head(T.settings), h("div", { class: "cu-ajustes" }, h("label", { class: "h-dato" }, h("span", null, T.name), name), h("div", { class: "h-dato" }, h("span", null, T.places), toggle),
    ...menuHooks.map((make) => make(row)), row(T.queue, () => void queue()), row(T.files, () => { closeSheet(); document.getElementById("f-archivos").click(); }),
    row(T.theme, () => { const root = document.documentElement, light = root.dataset.theme !== "light"; if (light) root.dataset.theme = "light"; else delete root.dataset.theme; try { localStorage.setItem("hoard-theme", light ? "light" : "dark"); } catch { /* this visit */ } }),
    h("a", { class: "h-fila", href: "/" }, h("span", { class: "h-crece" }, T.hermes))));
};

// ---- where we are
export const views = {};
/** What this screen is, for Ctrl K and Space: the page being read; on the others, nothing but what is touched. */
export function here(uri) {
  let meta = document.querySelector('meta[name="hoard-thing"]');
  if (!uri) { meta?.remove(); return; }
  if (!meta) { meta = document.createElement("meta"); meta.name = "hoard-thing"; document.head.append(meta); }
  meta.content = uri;
}
async function route(fetching = true) {
  here();
  const [name, ...rest] = decodeURIComponent(location.hash.slice(2)).split("/");
  back.hidden = !name;
  document.body.classList.toggle("cu-leyendo", Boolean(name));
  if (name && views[name]) { await views[name](main, title, ...rest); return; }
  if (name === "nota" && rest[0]) {                                // something of a day, opened from another app
    const found = await api("entries/" + rest[0]).then((r) => r.entry, () => null);
    history.replaceState(null, "", "#/");
    back.hidden = true;
    document.body.classList.remove("cu-leyendo");
    if (found) { await go(found.day); await detail({ ...found, when: found.local }); return; }
  }
  if (name === "dia" && /^\d{4}-\d\d-\d\d$/.test(rest[0] || "")) { day = rest[0]; history.replaceState(null, "", "#/"); back.hidden = true; document.body.classList.remove("cu-leyendo"); }
  await drawDay();
  if (fetching) { await Promise.all([load(), loadDay()]); await drawDay(); }
}
addEventListener("hashchange", () => { scrollTo(0, 0); void route(); });
let settle = 0;
const moved = (what) => {
  if (["added", "drawn", "removed", "changed", "problem"].includes(what)) paint();
  if (what === "sent" || what === "ahead") { clearTimeout(settle); settle = setTimeout(async () => { await Promise.all([load(), loadDay()]); paint(0); }, 700); }
};
Cola.channel?.addEventListener("message", (e) => moved(e.data?.what));
addEventListener("cuaderno", (e) => { if (e.detail?.what === "added" && day !== today() && location.hash.length < 3) day = today(); moved(e.detail?.what); });
document.addEventListener("cuaderno-cambio", () => { void loadDay().then(() => paint(0)); });
document.addEventListener("visibilitychange", () => { if (!document.hidden) { if (!sheet.hidden) return; void route(); } });
setInterval(() => { if (!document.hidden && sheet.hidden && location.hash.length < 3) void Promise.all([load(), loadDay()]).then(() => paint(0)); }, 45000);
void route();
