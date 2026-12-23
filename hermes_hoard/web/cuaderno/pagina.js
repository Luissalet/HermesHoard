// The page of a day: look at it, keep it, correct it where it is, or discard it. And the days one after another, as a book.
import { en, h, toast, push, canInstall, install } from "./captura.js";
import { here, api, views, dayHooks, menuHooks, openSheet, closeSheet, head, longDay, paint, state, load, svg, player, localImage } from "./app.js";

const T = en ? {
  keep: "Keep", kept: "Kept", discard: "Discard", discarded: "Discarded", correct: "Correct", done: "Done", undo: "Undo", see: "See the page", ready: "The page is ready", make: "Make the page", making: "Making it", another: "Another arrangement",
  edit: "Correct the text", save: "Save", remove: "Take out", caption: "Caption", hero: "Open the page with it", title: "Title", left: "Photos left out", add: "Put in", same: "very like another", blurred: "blurred", enough: "there were enough", aside: "you left it out",
  unreadable: "could not be read", fresh: (p, n) => [p ? (p === 1 ? "1 new photo" : `${p} new photos`) : "", n ? (n === 1 ? "1 new note" : `${n} new notes`) : ""].filter(Boolean).join(" and "), addFresh: "Add", yours: "As you said it", tidy: "Tidied up",
  tidyNow: "Tidy up the text", tidying: "Reading your notes", newp: "Add a paragraph", queued: "It will be done when there is network", from: "From", none: "No page yet", book: "Book", pages: (n) => n === 1 ? "1 page" : `${n} pages`, subtitle: "Subtitle",
  read: "Read", empty: "No pages kept yet", emptyHow: "The pages you keep are gathered here", copy: "Save the book", pdf: "PDF to read", print: "PDF to print", web: "Copy to keep (web)", preparing: "Preparing it", share: "Share", toDecide: "to decide", all: "All the days", onlyKept: "Only the kept ones", options: "More",
} : {
  keep: "Conservar", kept: "Conservada", discard: "Descartar", discarded: "Descartada", correct: "Corregir", done: "Hecho", undo: "Deshacer", see: "Ver la página", ready: "La página está lista", make: "Hacer la página", making: "Haciéndola", another: "Otra composición",
  edit: "Corregir el texto", save: "Guardar", remove: "Quitar", caption: "Pie de foto", hero: "Abrir la página con ella", title: "Título", left: "Fotos que se han quedado fuera", add: "Meter", same: "casi igual que otra", blurred: "movida", enough: "ya había bastantes", aside: "la dejaste fuera",
  unreadable: "no se ha podido leer", fresh: (p, n) => [p ? (p === 1 ? "1 foto nueva" : `${p} fotos nuevas`) : "", n ? (n === 1 ? "1 nota nueva" : `${n} notas nuevas`) : ""].filter(Boolean).join(" y "), addFresh: "Añadir", yours: "Tal como lo dijiste", tidy: "En limpio",
  tidyNow: "Pasar el texto a limpio", tidying: "Leyendo tus notas", newp: "Añadir un párrafo", queued: "Se hará cuando haya red", from: "Sale de", none: "Aún no hay página", book: "Libro", pages: (n) => n === 1 ? "1 página" : `${n} páginas`, subtitle: "Subtítulo",
  read: "Leer", empty: "Aún no hay páginas conservadas", emptyHow: "Aquí se juntan las que conservas", copy: "Guardar el libro", pdf: "PDF para leer", print: "PDF para imprenta", web: "Copia para guardar (web)", preparing: "Preparándolo", share: "Compartir", toDecide: "por decidir", all: "Todos los días", onlyKept: "Solo las conservadas", options: "Más",
};
const btn = (text, run, cls = "") => h("button", { type: "button", class: "nb-btn " + cls, onclick: run }, text);
const footer = (...kids) => h("footer", { class: "cu-decide nb-barra nb-abajo" }, ...kids);
let correcting = false, page = null, entries = [];

async function fetchDay(day) {
  const response = await fetch("/api/journal/days/" + day);
  if (!response.ok) throw new Error();
  const data = await response.json();
  page = data.page;
  entries = data.entries;
  return data;
}
// A decision or a correction goes now, or waits with the rest when there is no network.
async function act(day, method, body, said, undo) {
  try {
    const out = await Cola.act(`days/${day}/page`, method, body);
    if (out.queued) { ahead(body); toast(T.queued); return; }
    page = out.page;
    if (said) toast(said, undo && { title: T.undo, run: () => void act(day, "POST", { do: "undo" }).then(() => show(day)) });
  } catch (error) { toast(error.message === "no_model" ? (en ? "The model is not available now" : "El modelo no está disponible ahora") : error.message === "nothing_better" ? (en ? "Your own words are better as they are" : "Tus frases están mejor como están") : error.message); }
}
// With no network the page on screen already shows what was decided or written; the server does the same when it comes back.
function ahead(body) {
  const state = { keep: "kept", discard: "discarded", undo: "proposed" }[body.do], box = document.createElement("div");
  box.innerHTML = page.html;
  const node = body.block ? box.querySelector(`[data-b="${CSS.escape(body.block)}"]`) : body.title ? box.querySelector("[data-b=title]") : null;
  if (node && body.text === "") node.remove(); else if (node) node.textContent = body.text ?? body.title;
  const blocks = page.doc.blocks.filter((b) => b.id !== body.block || body.text !== "").map((b) => b.id === body.block ? { ...b, text: body.text } : b);
  page = { ...page, ...(state ? { state } : {}), html: box.innerHTML, doc: { ...page.doc, blocks, ...(body.title ? { title: body.title } : {}) } };
}
const main = document.getElementById("cu");
async function show(day) {
  const at = scrollY;
  if (!page) {
    main.replaceChildren(h("div", { class: "nb-vacio cu-vacio" }, h("b", null, T.none), entries.length ? btn(T.make, async () => { await act(day, "POST", { do: "make" }); await show(day); }, "nb-btn-1") : null));
    return;
  }
  here(page.uri);
  const sheet = h("div", { class: "cu-papel" + (correcting ? " cu-corrige" : "") });
  sheet.innerHTML = page.html;
  const fresh = page.fresh ? h("div", { class: "nb-aviso cu-fresco" }, h("span", { class: "nb-crece" }, T.fresh(page.fresh.photos.length, page.fresh.notes.length)), btn(T.addFresh, async () => { await act(day, "POST", { do: page.edited || page.state === "kept" ? "add" : "make" }); await show(day); }, "nb-btn-s")) : null;
  const run = (body, said, undo) => async () => { await act(day, "POST", body, said, undo); await show(day); };
  const bar = correcting
    ? footer(btn(T.options, () => void options(day)), btn(T.done, () => { correcting = false; void show(day); }, "nb-btn-1"))
    : page.state === "proposed" ? footer(btn(T.discard, run({ do: "discard" }, T.discarded, true)), btn(T.correct, () => { correcting = true; void show(day); }), btn(T.keep, run({ do: "keep" }, T.kept, true), "nb-btn-1"))
      : page.state === "discarded" ? footer(h("span", { class: "nb-crece" }, T.discarded), btn(T.undo, run({ do: "undo" })))
        : footer(h("span", { class: "nb-crece" }, T.kept), btn(T.correct, () => { correcting = true; void show(day); }), btn(T.share, () => void share(day)));
  main.className = "cu-lee";
  main.replaceChildren(...[fresh, sheet, bar].filter(Boolean));
  if (correcting) wire(sheet, day);
  scrollTo(0, at);
}
// Correcting happens on the page itself: touch a paragraph, the title or a photo.
function wire(sheet, day) {
  const touch = (node, run) => { node.tabIndex = 0; node.setAttribute("role", "button"); node.onclick = run; node.onkeydown = (e) => { if (e.key === "Enter" && e.target === node) run(); }; };
  for (const p of sheet.querySelectorAll("p[data-b]")) touch(p, () => paragraph(day, page.doc.blocks.find((b) => b.id === p.dataset.b)));
  for (const f of sheet.querySelectorAll("[data-f]")) touch(f, () => void picture(day, f.dataset.f));
  const title = sheet.querySelector("[data-b=title]");
  touch(title, () => {
    const field = h("input", { class: "nb-campo cu-largo", value: page.doc.title, "aria-label": T.title });
    openSheet(head(T.title), h("div", { class: "cu-det" }, field), h("footer", null, btn(T.save, async () => { await act(day, "PATCH", { title: field.value }); closeSheet(); await show(day); }, "nb-btn-1")));
    field.focus();
  });
}
function paragraph(day, block) {
  const area = h("textarea", { class: "cu-texto nb-lee", rows: 8, value: block.text, "aria-label": T.edit });
  const sources = (block.from || []).map((id) => entries.find((e) => e.id === id)).filter(Boolean);
  openSheet(head(T.edit), h("div", { class: "cu-det" }, area, sources.length ? h("div", { class: "cu-origen" }, h("small", null, T.from), ...sources.map((e) => h("div", null, e.kind === "voice" && player(e), h("p", { class: "cu-oido" }, e.heard?.text || e.text)))) : null),
    h("footer", null, btn(T.save, async () => { await act(day, "PATCH", { block: block.id, text: area.value }); closeSheet(); await show(day); }, "nb-btn-1"),
      btn(T.remove, async () => { await act(day, "PATCH", { block: block.id, text: "" }, T.remove, true); closeSheet(); await show(day); }, "nb-btn-x")));
}
async function picture(day, id) {
  const e = entries.find((x) => x.id === id), field = h("input", { class: "nb-campo cu-largo", value: page.doc.captions[id] || "", placeholder: T.caption, "aria-label": T.caption });
  const go = (body, said) => async () => { await act(day, "PATCH", { photo: id, ...body }, said, Boolean(said)); closeSheet(); await show(day); };
  openSheet(head(e ? e.local.slice(11, 16) : ""), h("div", { class: "cu-det" }, h("img", { src: (e?.image ? e.image + "&w=1280" : await localImage(id)), alt: "" }), field),
    h("footer", null, btn(T.save, async () => { await act(day, "PATCH", { photo: id, caption: field.value }); closeSheet(); await show(day); }, "nb-btn-1"), page.doc.hero !== id && btn(T.hero, go({ hero: true })), btn(T.remove, go({ remove: true }, T.remove), "nb-btn-x")));
}
async function options(day) {
  const run = (body) => async () => { closeSheet(); await act(day, "POST", body); await show(day); };
  const row = (text, go, on) => h("button", { type: "button", class: "nb-fila", onclick: go, "aria-pressed": on === undefined ? null : String(on) }, h("span", { class: "nb-crece" }, text));
  const outside = (page.doc.left || []).filter((r) => entries.some((e) => e.id === r.id));
  const versions = page.versions.length > 1 ? h("div", { class: "nb-seg cu-seg", role: "group" }, ...[["said", T.yours], ["model", T.tidy]].map(([k, name]) => h("button", { type: "button", "aria-pressed": String((page.doc.text_by === "model") === (k === "model")), onclick: run({ do: k }) }, name))) : null;
  openSheet(head(longDay(day)), h("div", { class: "cu-ajustes" }, versions, row(T.another, run({ do: "another" })),
    page.versions.includes("model") ? null : row(T.tidyNow, async () => { closeSheet(); toast(T.tidying); await act(day, "POST", { do: "tidy" }); await show(day); }),
    row(T.newp, () => { const area = h("textarea", { class: "cu-texto nb-lee", rows: 6, "aria-label": T.newp }); openSheet(head(T.newp), h("div", { class: "cu-det" }, area), h("footer", null, btn(T.save, async () => { if (area.value.trim()) await act(day, "PATCH", { add: true, text: area.value }); closeSheet(); await show(day); }, "nb-btn-1"))); area.focus(); }),
    page.back ? row(T.undo, run({ do: "undo" })) : null, page.state !== "discarded" ? row(T.discard, run({ do: "discard" })) : null),
    outside.length ? h("div", { class: "cu-fuera-l" }, h("h2", null, T.left), h("ul", null, ...outside.map((r) => { const e = entries.find((x) => x.id === r.id); return h("li", null, h("img", { src: e.image ? e.image + "&w=320" : "", alt: "", loading: "lazy" }), h("span", { class: "nb-crece" }, T[r.why] || ""), btn(T.add, async () => { closeSheet(); await act(day, "PATCH", { photo: r.id, add: true }); await show(day); }, "nb-btn-s")); }))) : null);
}
async function share(day) {
  const url = `${location.origin}/api/journal/days/${day}/page.html`;
  try { if (navigator.share) await navigator.share({ title: page.title, url }); else { await navigator.clipboard.writeText(url); toast(url); } } catch { /* closed without sharing */ }
}
views.pagina = async (_main, title, address) => {
  const day = address.split("~").pop();                            // an address from another app says which notebook too
  title.textContent = longDay(day);
  if (page?.day !== day) { correcting = false; page = null; }
  try { await fetchDay(day); } catch { if (!page) toast(en ? "Not opened on this phone yet" : "Aún no se ha abierto en este teléfono"); }
  await show(day);
};

// ---- on the day's list: the page in one line
dayHooks.push((box, day, shown) => {
  if (!shown) return;
  const p = shown.page, any = shown.entries.length;
  if (p && p.state !== "discarded") {
    const hero = shown.entries.find((e) => e.id === p.doc.hero);
    box.append(h("a", { class: "cu-pag" + (p.state === "proposed" ? " lista" : ""), href: "#/pagina/" + day, "data-hoard-thing": p.uri }, hero?.image ? h("img", { src: hero.image + "&w=320", alt: "" }) : h("i", null),
      h("span", { class: "nb-crece" }, h("b", null, p.title), h("small", null, p.state === "proposed" ? T.ready : T.kept, p.fresh ? `, ${T.fresh(p.fresh.photos.length, p.fresh.notes.length)}` : "")), h("span", { class: "nb-btn" + (p.state === "proposed" ? " nb-btn-1" : "") }, T.see)));
  } else if (any > 1) {
    const button = btn(p ? T.see : T.make, async () => { if (p) { location.hash = "#/pagina/" + day; return; } button.disabled = true; button.textContent = T.making; page = null; await act(day, "POST", { do: "make" }); location.hash = "#/pagina/" + day; }, "nb-btn-0 nb-btn-s");
    box.append(h("div", { class: "cu-hacer" }, button));
  }
});

// ---- the book
views.libro = async (main, title) => {
  await load();
  const book = state?.book;
  title.textContent = T.book;
  main.className = "cu-lee";
  const days = (state?.days || []).filter((d) => d.page && d.page.state !== "discarded");
  if (!book || !days.length) { main.replaceChildren(h("div", { class: "nb-vacio cu-vacio" }, h("b", null, T.empty), h("span", null, T.emptyHow))); return; }
  const field = (key, name) => h("input", { class: "cu-lib-" + key, value: book[key] || "", placeholder: name, "aria-label": name, onchange: async (e) => { try { await api("books/" + book.id, { method: "PATCH", body: { [key]: e.target.value } }); await load(); } catch (error) { toast(error.message); } } });
  const list = h("ol", { class: "cu-indice" }, ...days.map((d) => h("li", null, h("a", { href: "#/pagina/" + d.day }, h("span", null, longDay(d.day)), h("b", { class: "nb-crece" }, d.page.title), d.page.state === "proposed" && h("small", null, T.toDecide)))));
  const out = h("p", { class: "cu-sin", role: "status" });
  const make = (format, name) => btn(name, async (ev) => {
    const button = ev.currentTarget;
    button.disabled = true; out.textContent = T.preparing;
    try {
      const made = await api(`books/${book.id}/export`, { method: "POST", body: { format } });
      out.replaceChildren(h("a", { class: "nb-btn nb-btn-1", href: made.url, download: made.name }, `${made.name}, ${(made.bytes / 1048576).toFixed(1)} MB`));
    } catch (error) { out.textContent = error.message; } finally { button.disabled = false; }
  });
  main.replaceChildren(h("section", { class: "cu-libro" }, field("title", T.title), field("subtitle", T.subtitle), list, h("div", { class: "cu-exporta" }, h("a", { class: "nb-btn", href: `/api/journal/books/${book.id}/read`, target: "_blank", rel: "noopener" }, T.read), make("pdf", T.pdf), make("print", T.print), make("web", T.web)), out));
};
menuHooks.push((row) => row(T.book, () => { closeSheet(); setTimeout(() => { location.hash = "#/libro"; }, 60); }));
menuHooks.push((row) => canInstall() && row(en ? "Add to the home screen" : "Poner en la pantalla de inicio", () => { closeSheet(); void install(); }));
// From a computer: the address, to scan with the phone.
menuHooks.push((row) => matchMedia("(pointer: fine)").matches && row(en ? "Open on the phone" : "Abrir en el móvil", async () => {
  try {
    const { url, qr } = await api("phone"), code = h("div", { class: "cu-qr" });
    code.innerHTML = qr;
    openSheet(head(en ? "Open on the phone" : "Abrir en el móvil"), h("div", { class: "cu-det" }, url ? code : null, h("p", { class: "cu-sin" }, url || (en ? "Hermes is not published in your private network" : "Hermes no está publicado en tu red privada"))));
  } catch (error) { toast(error.message); }
}));
paint(0);
