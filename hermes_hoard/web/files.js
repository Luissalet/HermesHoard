// The files of a trip: opened inside the app, so a boarding pass shows at full brightness and width with no network, and
// added from the phone's files or its camera.
import { rootLanguage } from "./module-actions.js";

const en = rootLanguage() === "en";
const T = en ? { close: "Close", open: "Open the file", share: "Share", off: "This file was not kept on this device yet", big: "Tap to zoom" }
  : { close: "Cerrar", open: "Abrir el archivo", share: "Compartir", off: "Este archivo aún no se ha guardado en este dispositivo", big: "Toca para ampliar" };

export function openFile(file) {
  const back = document.activeElement;
  const box = document.createElement("div");
  box.className = "hf h-suelto";
  box.setAttribute("role", "dialog");
  box.setAttribute("aria-modal", "true");
  box.setAttribute("aria-label", file.name);
  const head = document.createElement("header");
  const title = document.createElement("b"); title.textContent = file.name;
  const make = (text, run) => { const b = document.createElement("button"); b.type = "button"; b.className = "h-btn h-btn-0"; b.textContent = text; b.onclick = run; return b; };
  const body = document.createElement("div"); body.className = "hf-hojas";
  let lock = null;
  const close = () => { box.remove(); removeEventListener("keydown", keys, true); removeEventListener("popstate", close); lock?.release?.().catch(() => {}); back?.focus?.(); };
  const keys = (e) => { if (e.key === "Escape") { e.stopPropagation(); leave(); } };
  const leave = () => { if (history.state?.hermesFile) history.back(); else close(); };
  const direct = document.createElement("a"); direct.className = "h-btn h-btn-0"; direct.href = file.url; direct.target = "_blank"; direct.rel = "noopener"; direct.textContent = T.open;
  head.append(title, direct);
  if (navigator.canShare) head.append(make(T.share, async () => {
    try {
      const blob = await (await fetch(file.url)).blob();
      const data = { files: [new File([blob], file.name, { type: file.mime })] };
      if (navigator.canShare(data)) await navigator.share(data);
    } catch { /* the person closed the sheet */ }
  }));
  head.append(make(T.close, leave));
  const pages = file.pages || (file.mime.startsWith("image/") ? 1 : 0);
  for (let n = 0; n < pages; n += 1) {
    const img = document.createElement("img");
    img.src = file.mime.startsWith("image/") ? file.url : `${file.url}/page/${n}`;
    img.alt = pages > 1 ? `${file.name}, ${n + 1}` : file.name;
    img.onclick = () => box.classList.toggle("hf-grande");
    img.onerror = () => { const p = document.createElement("p"); p.textContent = T.off; img.replaceWith(p); };
    body.append(img);
  }
  if (!pages) { const frame = document.createElement("iframe"); frame.src = file.url; frame.title = file.name; body.append(frame); }
  box.append(head, body);
  document.body.append(box);
  history.pushState({ hermesFile: true }, "");                      // the phone's back gesture closes the file, not the app
  addEventListener("popstate", close, { once: true });
  addEventListener("keydown", keys, true);
  head.lastChild.focus();
  navigator.wakeLock?.request("screen").then((l) => { lock = l; }).catch(() => {});   // the screen stays on at the gate
}

export function addFile(where) {
  return new Promise((resolve, reject) => {
    const input = document.createElement("input");
    input.type = "file";
    input.accept = "application/pdf,image/*,.pkpass,.ics,.txt";
    input.oncancel = () => resolve(null);
    input.onchange = async () => {
      const file = input.files[0];
      if (!file) { resolve(null); return; }
      try {
        const query = new URLSearchParams({ name: file.name, ...where });
        const response = await fetch("/shipments/api/trip-files?" + query, { method: "POST", headers: { "Content-Type": file.type || "application/octet-stream", "X-Hoard-Request": "1" }, body: file });
        const data = await response.json();
        if (!response.ok) throw new Error(data.error + (data.hint ? ". " + data.hint : ""));
        resolve(data.file);
      } catch (error) { reject(error instanceof TypeError ? new Error(en ? "No network: add it when there is" : "Sin red: añádelo cuando vuelva") : error); }
    };
    input.click();
  });
}
