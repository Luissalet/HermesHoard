import { node, request } from "./module-actions.js";

const bar = document.querySelector(".fusion-bar");
const copy = {
  es: { title: "Preparativos", pending: "pendientes", loading: "Cargando preparativos…",
    empty: "Añade lo que te queda por preparar para el viaje.", failed: "No se han podido cargar o guardar los preparativos.",
    retry: "Reintentar", label: "Nuevo preparativo", add: "Añadir", remove: "Quitar", save: "Guardar", close: "Cerrar" },
  en: { title: "Preparations", pending: "pending", loading: "Loading preparations…",
    empty: "Add what you still need to do before the trip.", failed: "Preparations could not be loaded or saved.",
    retry: "Retry", label: "New preparation", add: "Add", remove: "Remove", save: "Save", close: "Close" },
};

let renderVersion = 0;
async function render() {
  const version = ++renderVersion;
  document.getElementById("trip-preparations")?.remove();
  document.getElementById("trip-preparations-toggle")?.remove();
  const match = /^#\/?viaje\/([^/?]+)(?:\?|$)/.exec(location.hash);
  if (!match) return;
  const trip = decodeURIComponent(match[1]);
  const words = copy[document.documentElement.lang === "en" ? "en" : "es"];
  const button = node("button", words.title, { type: "button", className: "fusion-purchase-link", id: "trip-preparations-toggle" });
  button.setAttribute("aria-expanded", "false");
  button.setAttribute("aria-controls", "trip-preparations");
  const section = node("section", "", { className: "fusion-purchase", id: "trip-preparations", hidden: true });
  const title = node("h2", words.title, { id: "trip-preparations-title" });
  section.setAttribute("aria-labelledby", title.id);
  const status = node("p", words.loading);
  status.setAttribute("role", "status");
  const list = node("ul", "", { className: "preparations-list" });
  const form = node("form", "", { hidden: true });
  const label = node("label", words.label);
  const entry = node("input", "", { name: "title", required: true });
  label.append(entry);
  form.append(label, node("button", words.add, { type: "submit" }));
  const retry = node("button", words.retry, { type: "button", hidden: true });
  section.append(title, status, list, form, retry);
  bar.after(section);
  bar.append(button);
  button.onclick = () => {
    section.hidden = !section.hidden;
    button.setAttribute("aria-expanded", String(!section.hidden));
    if (!section.hidden && !form.hidden) entry.focus();
  };

  function show(data) {
    button.textContent = words.title + " (" + data.pending + ")";
    status.textContent = data.items.length ? data.pending + " " + words.pending : words.empty;
    form.hidden = false;
    list.replaceChildren(...data.items.map((item) => {
      const row = node("li");
      const check = node("input", "", { type: "checkbox", checked: item.done });
      check.setAttribute("aria-label", item.title);
      const edit = node("form");
      const name = node("input", "", { value: item.title, required: true });
      name.setAttribute("aria-label", item.title);
      const save = node("button", words.save, { type: "submit" });
      const remove = node("button", words.remove, { type: "button" });
      edit.append(name, save);
      row.append(check, edit, remove);
      check.onchange = () => void change({ task: item.id, done: check.checked });
      edit.onsubmit = (event) => {
        event.preventDefault();
        void change({ task: item.id, title: name.value });
      };
      remove.onclick = () => void change({ task: item.id, remove: true });
      return row;
    }));
  }

  let pending = false;
  async function change(values) {
    if (pending) return;
    pending = true;
    const controls = [...section.querySelectorAll("input, button")];
    controls.forEach((element) => { element.disabled = true; });
    try {
      const data = await request("/api/trip-preparations", "POST", { trip, ...values });
      if (version === renderVersion) {
        if (!values.task) entry.value = "";
        show(data);
      }
    } catch {
      status.textContent = words.failed;
      retry.hidden = false;
    } finally {
      controls.forEach((element) => { element.disabled = false; });
      pending = false;
    }
  }

  async function load() {
    retry.hidden = true;
    try {
      const data = await request("/api/trips/" + match[1] + "/preparations");
      if (version === renderVersion) show(data);
    } catch {
      status.textContent = words.failed;
      retry.hidden = false;
    }
  }

  form.onsubmit = (event) => {
    event.preventDefault();
    void change({ title: entry.value });
  };
  retry.onclick = () => void load();
  await load();
}

if (bar && location.pathname === "/shipments/") {
  window.addEventListener("hashchange", render);
  new MutationObserver(render).observe(document.documentElement, { attributeFilter: ["lang"] });
  void render();
}
