import React, { useState } from "react";
import FamilyLinks from "./FamilyLinks.jsx";

const labels = {
  es: { title: "Vigilar algo que ya tienes guardado", query: "Buscar en la memoria", search: "Buscar", loading: "Buscando…",
    empty: "No hay fichas que coincidan.", error: "La memoria no contesta: necesita el Hub encendido.",
    watch: "Vigilar", creating: "Creando vigilante…", failed: "No se ha podido abrir el vigilante. Vuelve a intentarlo.",
    cached: "Resultados de la última consulta guardada" },
  en: { title: "Watch something you already have", query: "Search the memory", search: "Search", loading: "Searching…",
    empty: "No matching records.", error: "The memory does not answer: it needs the Hub on.",
    watch: "Watch", creating: "Creating watcher…", failed: "The watcher could not be opened. Try again.",
    cached: "Results from the last saved lookup" },
};

export default function FamilyIntake({ lang, onCreated }) {
  const copy = labels[lang] || labels.es;
  const [results, setResults] = useState(null);
  const [busy, setBusy] = useState("");
  const [status, setStatus] = useState("");

  async function search(event) {
    event.preventDefault();
    const query = new FormData(event.currentTarget).get("query").trim();
    if (!query) return;
    setBusy("search");
    setResults(null);
    setStatus(copy.loading);
    try {
      const response = await fetch("/api/watcher-sources?" + new URLSearchParams({ query }));
      if (!response.ok) throw new Error();
      const result = await response.json();
      setResults(result.items);
      setStatus(result.items.length ? (result.cached ? copy.cached : "") : copy.empty);
    } catch {
      setStatus(copy.error);
    } finally {
      setBusy("");
    }
  }

  async function watch(source) {
    setBusy(source);
    setStatus(copy.creating);
    try {
      const response = await fetch("/api/watcher-sources", { method: "POST",
        headers: { "Content-Type": "application/json" }, body: JSON.stringify({ source }) });
      if (!response.ok) throw new Error();
      const result = await response.json();
      onCreated();
      location.assign(result.url);
    } catch {
      setStatus(copy.failed);
    } finally {
      setBusy("");
    }
  }

  return <details>
    <summary className="cursor-pointer font-semibold" style={{ display: "list-item", listStyle: "disclosure-closed inside", lineHeight: "40px" }}>{copy.title}</summary>
    <form className="flex flex-wrap items-end gap-2 pb-3" onSubmit={search}>
      <label className="grid min-w-0 flex-1 basis-52 gap-1">
        {copy.query}
        <input className="field" name="query" type="search" required />
      </label>
      <button className="btn btn-primary" type="submit" disabled={!!busy}>{copy.search}</button>
    </form>
    <p className="help" role="status">{status}</p>
    {!!results?.length && <ul className="m-0 list-none space-y-2 p-0">
      {results.map((entry) => <li key={entry.uri} className="flex flex-wrap items-center gap-2 py-1">
        <div className="min-w-0 flex-1 basis-44 break-words">
          <span className="font-semibold">{entry.title}</span>
          <div className="help break-all"><FamilyLinks lang={lang}>{entry.uri}</FamilyLinks></div>
        </div>
        <button className="btn btn-sm" type="button" disabled={!!busy} onClick={() => watch(entry.uri)}>{copy.watch}</button>
      </li>)}
    </ul>}
  </details>;
}
