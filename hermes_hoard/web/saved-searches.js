import { node, request } from "./module-actions.js";

const labels = {
  es: { save: "Guardar búsqueda", saved: "Búsqueda guardada", removed: "Búsqueda quitada", remove: "Quitar",
    title: "Búsquedas guardadas", error: "No se han podido consultar o guardar las búsquedas.", retry: "Reintentar" },
  en: { save: "Save search", saved: "Search saved", removed: "Search removed", remove: "Remove",
    title: "Saved searches", error: "Saved searches could not be loaded or updated.", retry: "Retry" },
};

export function mountSavedSearches(language, kinds, open) {
  const copy = labels[language];
  const area = document.getElementById("saved-searches");
  const save = node("button", copy.save, { type: "button", className: "secondary", hidden: true });
  const status = node("p");
  status.setAttribute("role", "status");
  const panel = node("details", "", { hidden: true });
  const heading = node("summary", copy.title);
  const list = node("ul", "", { className: "saved-search-list" });
  panel.append(heading, list);
  area.append(save, status, panel);
  let current = {};
  let busy = false;
  let version = 0;

  function render(items) {
    panel.hidden = !items.length;
    list.replaceChildren(...items.map((entry) => {
      const row = node("li");
      const run = node("button", entry.query, { type: "button", className: "saved-search-run" });
      if (entry.kind && kinds[entry.kind]) run.append(node("span", kinds[entry.kind]));
      const remove = node("button", copy.remove, { type: "button", className: "secondary" });
      remove.setAttribute("aria-label", copy.remove + " " + entry.query);
      run.onclick = () => open(entry);
      remove.onclick = () => void change({ ...entry, remove: true }, panel);
      row.append(run, remove);
      return row;
    }));
  }

  async function load() {
    const ticket = ++version;
    status.textContent = "";
    try {
      const { items } = await request("/api/saved-searches");
      if (ticket === version) render(items);
    } catch {
      if (ticket !== version) return;
      status.textContent = copy.error + " ";
      const retry = node("button", copy.retry, { type: "button", className: "secondary" });
      retry.onclick = load;
      status.append(retry);
    }
  }

  async function change(values, source) {
    if (busy) return;
    busy = true;
    ++version;
    save.disabled = true;
    try {
      render((await request("/api/saved-searches", "POST", values)).items);
      status.textContent = values.remove ? copy.removed : copy.saved;
      if (!values.remove) panel.open = true;
      if (source === panel && !panel.hidden) heading.focus();
    } catch {
      status.textContent = copy.error;
    } finally {
      busy = false;
      save.disabled = false;
    }
  }

  save.onclick = () => void change(current, save);
  void load();
  return (query, kind) => {
    current = { query, kind };
    save.hidden = !query;
  };
}
