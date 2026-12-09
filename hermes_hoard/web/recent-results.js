import { node } from "./module-actions.js";

const storageKey = "hermes:recent-results";
const limit = 6;

const labels = {
  es: { title: "Fichas recientes", clear: "Borrar historial" },
  en: { title: "Recently opened", clear: "Clear history" },
};

export function recentResults(storage) {
  let items = [];
  function list() {
    try {
      if (storage) {
        const saved = JSON.parse(storage.getItem(storageKey) || "[]");
        if (Array.isArray(saved)) items = saved;
      }
    } catch { /* Keep the list available in the current page. */ }
    return items;
  }

  return {
    list,
    remember(entry) {
      items = [entry, ...list().filter((item) => item.url !== entry.url)].slice(0, limit);
      try { storage?.setItem(storageKey, JSON.stringify(items)); } catch { storage = null; }
    },
    clear() {
      items = [];
      try { storage?.removeItem(storageKey); } catch { storage = null; }
    },
  };
}

export function mountRecentResults(language, kinds, input) {
  let storage;
  try { storage = localStorage; } catch { /* A temporary list still works. */ }
  const history = recentResults(storage);
  const copy = labels[language];
  const area = document.getElementById("recent-results");
  const heading = node("h3", copy.title);
  const clear = node("button", copy.clear, { className: "secondary", type: "button" });
  const header = node("div", "", { className: "recent-results-header" });
  const list = node("ul", "", { className: "today-list" });
  header.append(heading, clear);
  area.append(header, list);

  function render() {
    const items = history.list();
    area.hidden = !items.length;
    list.replaceChildren(...items.map((entry) => {
      const row = node("li");
      const link = node("a", "", { href: entry.url });
      link.append(node("strong", entry.title || kinds[entry.kind]), node("span", kinds[entry.kind]));
      link.addEventListener("click", () => history.remember(entry));
      link.addEventListener("auxclick", (event) => {
        if (event.button === 1) history.remember(entry);
      });
      row.append(link);
      return row;
    }));
  }

  clear.onclick = () => {
    history.clear();
    render();
    input.focus();
  };
  window.addEventListener("pageshow", render);
  window.addEventListener("storage", (event) => {
    if (event.key === storageKey || event.key === null) render();
  });
  render();
  return {
    links: () => [...list.querySelectorAll("a")],
    remember(row, url) {
      history.remember({ title: row.title, kind: row.kind, url });
      render();
    },
  };
}
