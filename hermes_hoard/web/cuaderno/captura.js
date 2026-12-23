// Leaving something in the notebook: a photo, a recording, a sentence. This file needs nothing from the rest of the page nor
// from the server: if either fails, what is left here is still kept on the phone.
import { rootLanguage } from "../module-actions.js";

export const en = rootLanguage() === "en";
document.documentElement.lang = en ? "en" : "es";
if (en) {
  for (const n of document.querySelectorAll("[data-en]")) n.textContent = n.dataset.en;
  for (const n of document.querySelectorAll("[data-en-label]")) n.setAttribute("aria-label", n.dataset.enLabel);
}
const T = en ? {
  saved: "Saved", photos: (n) => n === 1 ? "1 photo saved" : `${n} photos saved`, again: (n) => n === 1 ? "1 was already here" : `${n} were already here`, no: (n) => n === 1 ? "1 file could not be read" : `${n} files could not be read`,
  saving: (a, b) => `Saving ${a} of ${b}`, keep: "Save", drop: "Discard", dropped: "Discarded", undo: "Undo", rescued: "The recording that was cut short is saved", mic: "The browser has no permission to use the microphone",
  nomic: "There is no microphone here", write: "What happened", note: "Note", full: "The phone has no room left. Free some space and try again", placeAsk: "Keep the place of each thing?", yes: "Yes", nope: "No",
  noplace: "The phone gave no permission for the place. Photos that carry it will still have it", up: (n) => n === 1 ? "1 to send" : `${n} to send`, off: (n) => n === 1 ? "No network, 1 kept" : `No network, ${n} kept`,
  offlineReady: "It works without a network now", homeAsk: "Put it on the home screen?", room: "Making room", unsaved: (n) => `The phone is full: ${n === 1 ? "1 was not kept" : n + " were not kept"}. Free some space and choose ${n === 1 ? "it" : "them"} again`, sending: (n) => n === 1 ? "Sending 1" : `Sending ${n}`, all: "All sent", later: (n) => n === 1 ? "1 original waits for wifi" : `${n} originals wait for wifi`, open: "Take a photo", recording: "Recording", shared: (n) => n === 1 ? "1 saved" : `${n} saved`,
} : {
  saved: "Guardado", photos: (n) => n === 1 ? "1 foto guardada" : `${n} fotos guardadas`, again: (n) => n === 1 ? "1 ya estaba" : `${n} ya estaban`, no: (n) => n === 1 ? "1 archivo no se ha podido leer" : `${n} archivos no se han podido leer`,
  saving: (a, b) => `Guardando ${a} de ${b}`, keep: "Guardar", drop: "Descartar", dropped: "Descartado", undo: "Deshacer", rescued: "Guardada la grabación que se quedó a medias", mic: "El navegador no tiene permiso para usar el micrófono",
  nomic: "Aquí no hay micrófono", write: "Qué ha pasado", note: "Nota", full: "El teléfono no tiene sitio. Libera espacio y vuelve a probar", placeAsk: "¿Guardar el lugar de cada cosa?", yes: "Sí", nope: "No",
  noplace: "El teléfono no ha dado permiso para el lugar. Las fotos que lo lleven dentro sí lo tendrán", up: (n) => n === 1 ? "1 por subir" : `${n} por subir`, off: (n) => n === 1 ? "Sin red, 1 guardado" : `Sin red, ${n} guardados`,
  offlineReady: "Ya funciona sin red", homeAsk: "¿Ponerlo en la pantalla de inicio?", room: "Haciendo sitio", unsaved: (n) => `El teléfono está lleno: ${n === 1 ? "1 no se ha guardado" : n + " no se han guardado"}. Libera espacio y ${n === 1 ? "vuelve a elegirla" : "vuelve a elegirlas"}`, sending: (n) => n === 1 ? "Subiendo 1" : `Subiendo ${n}`, all: "Todo subido", later: (n) => n === 1 ? "1 original espera al wifi" : `${n} originales esperan al wifi`, open: "Hacer una foto", recording: "Grabando", shared: (n) => n === 1 ? "1 guardado" : `${n} guardados`,
};
const $ = (id) => document.getElementById(id);
export function h(tag, props, ...kids) {
  const node = document.createElement(tag);
  for (const [k, v] of Object.entries(props || {})) {
    if (v === undefined || v === null || v === false) continue;
    if (k.startsWith("on")) node.addEventListener(k.slice(2), v);
    else if (k === "class") node.className = v;
    else if (k === "style" && typeof v === "object") for (const [a, b] of Object.entries(v)) node.style.setProperty(a, b);
    else if (k in node && !["list", "href", "form", "width", "height"].includes(k)) node[k] = v;
    else node.setAttribute(k, v === true ? "" : v);
  }
  node.append(...kids.flat(3).filter((x) => x !== null && x !== undefined && x !== false && x !== ""));
  return node;
}
let toastClock = 0;
export function toast(text, action, ms = 0) {
  document.querySelector(".cu-toast")?.remove();
  const node = h("div", { class: "nb-toast nb-suelto cu-toast", role: "status" }, h("span", { class: "nb-crece" }, text), action && h("button", { type: "button", class: "nb-btn nb-btn-0 nb-btn-s", onclick: () => { node.remove(); action.run(); } }, action.title));
  document.body.append(node);
  clearTimeout(toastClock);
  toastClock = setTimeout(() => node.remove(), ms || (action ? 7000 : 3200));
}
const problem = (error) => toast(error?.name === "QuotaExceededError" ? T.full : error?.message || String(error));

// ---- where: the phone's own reading, only if the person wants it
let fix = null, watching = 0;
const placeWanted = () => Cola.setting("places");
function watch() {
  if (watching || !navigator.geolocation) return;
  watching = navigator.geolocation.watchPosition((p) => { fix = { lat: +p.coords.latitude.toFixed(6), lon: +p.coords.longitude.toFixed(6), accuracy: Math.round(p.coords.accuracy), at: Date.now() }; },
    (error) => { if (error.code === 1) stopWatching(); }, { enableHighAccuracy: true, maximumAge: 60000, timeout: 60000 });
}
function stopWatching() { if (watching) navigator.geolocation.clearWatch(watching); watching = 0; }
const here = () => fix && Date.now() - fix.at < 240000 && fix.accuracy < 2500 ? { lat: fix.lat, lon: fix.lon, accuracy: fix.accuracy } : null;
// The reading may arrive after the thing is kept: then it is added to it.
async function place(id) {
  if (await placeWanted() !== true || !navigator.geolocation) return;
  watch();
  for (let i = 0; i < 40 && !here(); i += 1) await new Promise((r) => setTimeout(r, 500));
  const item = await Cola.get(id);
  if (here() && item && item.meta.lat === undefined) { await Cola.edit(id, { ...here(), place_from: "phone" }); void push(); }
}
async function askPlace() {
  if (await placeWanted() !== undefined || $("cu-lugar") || !navigator.geolocation) return;
  $("cu-instalar")?.remove();                                                   // one question at a time
  const answer = (yes) => async () => {
    line.remove();
    await Cola.setting("places", yes);
    if (yes) navigator.geolocation.getCurrentPosition((p) => { fix = { lat: +p.coords.latitude.toFixed(6), lon: +p.coords.longitude.toFixed(6), accuracy: Math.round(p.coords.accuracy), at: Date.now() }; watch(); },
      (error) => { if (error.code === 1) toast(T.noplace); }, { enableHighAccuracy: true, timeout: 20000 });
  };
  const line = h("div", { class: "cu-pregunta", id: "cu-lugar" }, h("span", { class: "nb-crece" }, T.placeAsk), h("button", { type: "button", class: "nb-btn", onclick: answer(false) }, T.nope), h("button", { type: "button", class: "nb-btn", onclick: answer(true) }, T.yes));
  $("cu-pie").before(line);
}

// ---- on the home screen: offered once, and always there under "More"
let installer = null;
addEventListener("beforeinstallprompt", (event) => { event.preventDefault(); installer = event; void askInstall(); });
addEventListener("appinstalled", () => { installer = null; $("cu-instalar")?.remove(); });
export const canInstall = () => Boolean(installer);
export async function install() {
  $("cu-instalar")?.remove();
  const event = installer;
  installer = null;
  await event?.prompt();
}
async function askInstall() {
  if ($("cu-instalar") || await Cola.setting("install") === false) return;
  $("cu-pie").before(h("div", { class: "cu-pregunta", id: "cu-instalar" }, h("span", { class: "nb-crece" }, T.homeAsk),
    h("button", { type: "button", class: "nb-btn", onclick: () => { $("cu-instalar").remove(); void Cola.setting("install", false); } }, T.nope), h("button", { type: "button", class: "nb-btn", onclick: () => void install() }, T.yes)));
}

// ---- photos
const kept = new Set();                                            // what was just left, for whoever draws the list
async function photos(files, source) {
  const list = [...files], counts = { ok: 0, again: 0, no: 0, full: 0 };
  let last = "";
  for (const [i, file] of list.entries()) {
    if (list.length > 2) toast(T.saving(i + 1, list.length));
    try {
      const made = await Cola.addFile(file, source, { place: here() });
      counts[made.again ? "again" : "ok"] += 1;
      if (!made.again) { last = made.id; kept.add(made.id); if (source === "camera") void place(made.id); }
      if (i === 0) void push();
    } catch (error) { if (error?.name === "QuotaExceededError") { counts.full = list.length - i; break; } counts.no += 1; }
  }
  const said = [counts.full ? T.unsaved(counts.full) : "", counts.ok ? T.photos(counts.ok) : "", counts.again ? T.again(counts.again) : "", counts.no ? T.no(counts.no) : ""].filter(Boolean).join(". ");
  toast(said, counts.ok === 1 && list.length === 1 ? { title: T.undo, run: () => undo(last) } : null, counts.full ? 12000 : 0);
  navigator.vibrate?.(12);
  void push();
  void askPlace();
}
async function undo(id) {
  const item = await Cola.get(id);
  await Cola.remove(id);
  if (item?.reducedSent || item?.state === "sent") await fetch("/api/journal/entries/" + id, { method: "PATCH", headers: { "Content-Type": "application/json", "X-Hoard-Request": "1" }, body: '{"deleted":true}' }).catch(() => {});
  toast(T.dropped);
  document.dispatchEvent(new CustomEvent("cuaderno-cambio"));
}
for (const [button, input, source] of [["b-foto", "f-foto", "camera"], ["b-galeria", "f-galeria", "gallery"], [null, "f-archivos", "gallery"]]) {
  if (button) $(button).onclick = () => $(input).click();
  $(input).onchange = async () => { const files = [...$(input).files]; if (files.length) await photos(files, source); $(input).value = ""; };
}
addEventListener("paste", (e) => { if (e.target.closest?.("textarea,input")) return; const files = [...(e.clipboardData?.files || [])]; if (files.length) { e.preventDefault(); void photos(files, "gallery"); } });
addEventListener("dragover", (e) => { if ([...(e.dataTransfer?.types || [])].includes("Files")) e.preventDefault(); });
addEventListener("drop", (e) => { const files = [...(e.dataTransfer?.files || [])]; if (files.length) { e.preventDefault(); void photos(files, "gallery"); } });

// ---- the panel over the bar: recording and writing
const pie = $("cu-pie");
function panel(node) {
  document.querySelector(".cu-panel")?.remove();
  pie.hidden = Boolean(node);
  document.body.classList.toggle("cu-ocupado", Boolean(node));
  if (node) pie.before(node);
}

const clock = (s) => `${Math.floor(s / 60)}:${String(Math.floor(s % 60)).padStart(2, "0")}`;
let live = null;
async function record() {
  if (live) return;
  if (!navigator.mediaDevices?.getUserMedia || !window.MediaRecorder) { toast(T.nomic); return; }
  live = { rec: "" };
  let stream;
  try { stream = await navigator.mediaDevices.getUserMedia({ audio: { channelCount: 1, noiseSuppression: true, autoGainControl: true, echoCancellation: false } }); } catch (error) {
    live = null;
    toast(error.name === "NotAllowedError" ? T.mic : T.nomic);
    return;
  }
  const mime = ["audio/webm;codecs=opus", "audio/mp4", "audio/ogg;codecs=opus"].find((t) => MediaRecorder.isTypeSupported(t)) || "";
  const recorder = new MediaRecorder(stream, { ...(mime ? { mimeType: mime } : {}), audioBitsPerSecond: 40000 });
  const rec = Date.now().toString(36) + Math.random().toString(36).slice(2, 7);
  const started = Date.now(), levels = [], writes = [];
  live = { rec };
  let release = () => {};
  navigator.locks?.request("hermes-cuaderno-rec:" + rec, () => new Promise((r) => { release = r; })).catch(() => {});
  await Cola.recordings.start(rec, { mime: recorder.mimeType || mime, place: here() });
  recorder.ondataavailable = (e) => { if (e.data.size) writes.push(Cola.recordings.piece(rec, e.data).catch(problem)); };

  const time = h("b", { class: "cu-tiempo" }, "0:00"), wave = h("canvas", { class: "cu-onda", width: 600, height: 80 });
  const end = async (keep) => {
    if (live?.ending) return;
    live = { rec, ending: true };
    clearInterval(tick);
    const stopped = new Promise((r) => { recorder.onstop = r; });
    if (recorder.state !== "inactive") { recorder.stop(); await stopped; }
    for (const track of stream.getTracks()) track.stop();
    audio?.close().catch(() => {});
    lock?.release?.().catch(() => {});
    await Promise.all(writes);
    panel(null);
    try {
      if (keep) {
        const seconds = (Date.now() - started) / 1000, step = Math.max(1, levels.length / 120);
        const peaks = levels.length ? Array.from({ length: Math.min(120, levels.length) }, (_, i) => +Math.max(...levels.slice(Math.floor(i * step), Math.floor((i + 1) * step) || 1)).toFixed(3)) : [];
        const made = await Cola.recordings.finish(rec, { seconds: +seconds.toFixed(1), peaks, place: here() });
        if (made) { kept.add(made.id); toast(T.saved, { title: T.undo, run: () => undo(made.id) }); navigator.vibrate?.(12); void place(made.id); }
      } else { await Cola.recordings.drop(rec); toast(T.dropped); }
    } catch (error) { problem(error); }
    release();
    live = null;
    void push();
    if (keep) void askPlace();
  };
  panel(h("section", { class: "cu-panel cu-graba", role: "group", "aria-label": T.recording }, h("div", { class: "cu-graba-lin" }, h("i", { class: "cu-rojo" }), time, wave),
    h("div", { class: "cu-dos" }, h("button", { type: "button", class: "nb-btn", onclick: () => end(false) }, T.drop), h("button", { type: "button", class: "nb-btn nb-btn-1", id: "b-guardar-voz", onclick: () => end(true) }, T.keep))));
  recorder.start(1000);
  recorder.onerror = () => end(true);
  stream.getAudioTracks()[0].onended = () => end(true);                        // a call came in: what was said is kept
  let audio = null, analyser = null, lock = null;
  try { audio = new AudioContext(); analyser = audio.createAnalyser(); analyser.fftSize = 512; audio.createMediaStreamSource(stream).connect(analyser); } catch { /* no picture of the sound, same recording */ }
  navigator.wakeLock?.request("screen").then((l) => { lock = l; }).catch(() => {});
  const samples = new Float32Array(512), pen = wave.getContext("2d");
  const tick = setInterval(() => {
    time.textContent = clock((Date.now() - started) / 1000);
    let level = 0;
    if (analyser) { analyser.getFloatTimeDomainData(samples); level = Math.min(1, Math.sqrt(samples.reduce((n, x) => n + x * x, 0) / samples.length) * 4); }
    levels.push(level);
    pen.clearRect(0, 0, 600, 80);
    pen.fillStyle = getComputedStyle(wave).color;
    levels.slice(-100).forEach((l, i, a) => { const tall = Math.max(3, l * 76); pen.fillRect(600 - (a.length - i) * 6, 40 - tall / 2, 3, tall); });
  }, 100);
}
$("b-voz").onclick = () => void record();

// The sentence being written is kept as it is typed, in the same storage as the rest: closing the app does not lose it.
let draft = "", writing = Promise.resolve(), unsaved = 0;
function keepDraft(text) {
  draft = text;
  clearTimeout(unsaved);
  unsaved = setTimeout(() => { writing = writing.then(() => Cola.setting("draft", draft)).catch(() => {}); }, 60);
}
function write(text = draft) {
  const area = h("textarea", { class: "cu-texto nb-lee", placeholder: T.write, rows: 4, "aria-label": T.note, enterKeyHint: "enter" });
  area.value = text;
  const grow = () => { area.style.height = "auto"; area.style.height = Math.min(area.scrollHeight + 2, innerHeight * .5) + "px"; };
  area.oninput = () => { keepDraft(area.value); grow(); };
  const close = () => { keepDraft(""); panel(null); };
  const save = async () => {
    const said = area.value.trim();
    if (!said) { close(); return; }
    try {
      const made = await Cola.addText(said, { place: here() });
      kept.add(made.id);
      close();
      toast(T.saved, { title: T.undo, run: () => undo(made.id) });
      void place(made.id);
      void push();
      void askPlace();
    } catch (error) { problem(error); }
  };
  const drop = () => { const old = area.value; close(); if (old.trim()) toast(T.dropped, { title: T.undo, run: () => { keepDraft(old); write(old); } }); };
  area.onkeydown = (e) => { if (e.key === "Enter" && (e.ctrlKey || e.metaKey)) void save(); };
  panel(h("section", { class: "cu-panel cu-escribe" }, area, h("div", { class: "cu-dos" }, h("button", { type: "button", class: "nb-btn", onclick: drop }, T.drop), h("button", { type: "button", class: "nb-btn nb-btn-1", id: "b-guardar-texto", onclick: () => void save() }, T.keep))));
  grow();
  area.focus();
}
$("b-escribir").onclick = () => write();

// ---- sending, and saying how it goes
const state = $("cu-estado");
let reach = true, busy = false, timer = 0;
export async function status() {
  const { items, later } = await Cola.pending();
  state.hidden = false;
  state.classList.toggle("cu-espera", items > 0);
  state.textContent = items ? (!reach ? T.off(items) : busy ? T.sending(items) : T.up(items)) : later ? T.later(later) : T.all;
  return { items, later };
}
export async function push() {
  clearTimeout(timer);
  void Cola.wake();
  if (busy) { Cola.channel?.postMessage({ what: "again" }); again = true; return; }
  busy = true;
  try {
    do {
      again = false;
      await status();
      const out = await Cola.send();
      if (!out.busy) reach = !out.away;
    } while (again && reach);
  } catch { /* the phone's storage did not answer: next time */ } finally { busy = false; }
  const { items } = await status();
  if (items) timer = setTimeout(() => { if (!document.hidden) void push(); }, reach ? 4000 : 20000);
}
let again = false;
let drawing = 0;
const refresh = () => { clearTimeout(drawing); drawing = setTimeout(() => void status(), 150); };
Cola.channel?.addEventListener("message", (e) => { if (e.data?.what === "sent" || e.data?.what === "ahead") reach = true; refresh(); });
addEventListener("cuaderno", (e) => { if (e.detail?.what === "room") toast(T.room, null, 4000); refresh(); });
addEventListener("online", () => { reach = true; void push(); });
addEventListener("offline", () => { reach = false; void status(); });
document.addEventListener("visibilitychange", async () => { if (document.hidden) { stopWatching(); return; } if (await placeWanted() === true) watch(); void push(); });

// ---- opening: nothing here is waited for by the rest of the page
export { kept, photos, undo, record, write, clock };
(async () => {
const asked = new URLSearchParams(location.search);
// Opened from a trip, the way back leads to that trip for as long as this window lasts.
if (asked.get("viaje")) sessionStorage.setItem("cuaderno-viaje", asked.get("viaje"));
const trip = sessionStorage.getItem("cuaderno-viaje"), way = document.getElementById("cu-volver");
if (trip && way) { way.href = "/shipments/#/viaje/" + encodeURIComponent(trip); way.textContent = en ? "← Trip" : "← Viaje"; way.setAttribute("aria-label", en ? "Back to the trip" : "Volver al viaje"); }
if (location.search) history.replaceState(null, "", location.pathname + location.hash);
if ("serviceWorker" in navigator) void (async () => {
  // the rest of Hermes has its own worker over this address: what counts is this page's
  const own = await navigator.serviceWorker.getRegistration("/cuaderno/").then((r) => r?.active && r.scope.endsWith("/cuaderno/"), () => null);
  const r = await navigator.serviceWorker.register("/cuaderno/sw.js", { scope: "/cuaderno/" });
  if (own) { r.active?.postMessage("fill"); r.update?.().catch(() => {}); return; }
  const worker = r.installing || r.waiting || r.active;
  if (worker && worker.state !== "activated") await new Promise((ok) => worker.addEventListener("statechange", () => { if (worker.state === "activated") ok(); }));
  if (await caches.match("/cuaderno/")) toast(T.offlineReady, null, 6000);     // from here on it opens and keeps things with no network
})().catch(() => {});
navigator.storage?.persist?.().catch(() => {});                      // so that the phone does not clear it when it runs short of room
try {
  const held = new Set((await navigator.locks?.query?.())?.held?.map((l) => l.name) || []);
  if (![...held].some((n) => n.startsWith("hermes-cuaderno-rec:"))) {
    const rescued = await Cola.recordings.rescue();
    if (rescued.length) toast(T.rescued);
  }
} catch { /* the queue is read again below */ }
if (asked.has("compartido")) {
  const [ok, old, no] = ["compartido", "repetido", "fallo"].map((k) => Number(asked.get(k)) || 0);
  toast([ok ? T.shared(ok) : "", old ? T.again(old) : "", no ? T.no(no) : ""].filter(Boolean).join(". ") || T.no(1));
}
draft = await Cola.setting("draft").catch(() => "") || "";
if (asked.get("do") === "voz") void record();
else if (asked.get("do") === "escribir") write();
else if (asked.get("do") === "foto") panel(h("section", { class: "cu-panel" }, h("button", { type: "button", class: "nb-btn nb-btn-1 cu-grande", onclick: () => { panel(null); $("f-foto").click(); } }, T.open)));
else if (draft && !document.querySelector(".cu-panel")) write();
if (await placeWanted() === true) watch();
void Cola.tidy().catch(() => {});
void push();
})().catch(problem);
