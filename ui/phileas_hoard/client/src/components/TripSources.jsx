import React, { useState } from "react";
import { FamilyLinks } from "../../../../shared/Family.jsx";
import { Section } from "./ui.jsx";

const copy = {
  es: { title: "Referencias de la familia", query: "Nombre o dirección de familia", search: "Buscar en la memoria",
    attach: "Adjuntar", attached: "Referencia adjunta", removed: "Referencia quitada", remove: "Quitar",
    empty: "Todavía no hay referencias adjuntas.", noMatches: "No hay resultados para esa búsqueda.",
    searching: "Buscando en la memoria…", saving: "Guardando referencias…",
    searchError: "No se ha podido consultar la memoria. Reinténtalo.", saveError: "No se han podido guardar las referencias." },
  en: { title: "Family references", query: "Name or family address", search: "Search the family memory",
    attach: "Attach", attached: "Reference attached", removed: "Reference removed", remove: "Remove",
    empty: "No references attached yet.", noMatches: "No results for this search.",
    searching: "Searching family memory…", saving: "Saving references…",
    searchError: "Could not search family memory. Try again.", saveError: "Could not save the references." },
};

export default function TripSources({ tripId, sources, lang }) {
  const t = copy[lang] || copy.es;
  const [items, setItems] = useState(sources);
  const [query, setQuery] = useState("");
  const [results, setResults] = useState([]);
  const [message, setMessage] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const direct = query.trim().startsWith("hoard://");

  async function change({ uri, title }, remove = false) {
    setBusy(true);
    setError("");
    setMessage(t.saving);
    try {
      const response = await fetch("/api/trip-family-sources", {
        method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ trip: tripId, source: uri, title, remove }),
      });
      if (!response.ok) throw new Error();
      setItems((await response.json()).items);
      setMessage(remove ? t.removed : t.attached);
    } catch {
      setError(t.saveError);
      setMessage("");
    } finally {
      setBusy(false);
    }
  }

  async function find(event) {
    event.preventDefault();
    const value = query.trim();
    if (!value) return;
    if (direct) {
      await change({ uri: value });
      return;
    }
    setBusy(true);
    setError("");
    setResults([]);
    setMessage(t.searching);
    try {
      const response = await fetch("/api/trip-family-search?" + new URLSearchParams({ query: value }));
      if (!response.ok) throw new Error();
      const found = (await response.json()).items;
      setResults(found);
      setMessage(found.length ? "" : t.noMatches);
    } catch {
      setError(t.searchError);
      setMessage("");
    } finally {
      setBusy(false);
    }
  }

  return <Section id="trip-family-sources" title={t.title} count={items.length}>
    <div className="panel space-y-3">
      {items.length ? <ul className="m-0 list-none space-y-2 p-0">
        {items.map((entry) => <li key={entry.uri} className="flex flex-wrap items-center justify-between gap-2">
          <div className="min-w-0">
            {entry.title && <strong className="block break-words">{entry.title}</strong>}
            <FamilyLinks className="help break-all" lang={lang}>{entry.uri}</FamilyLinks>
          </div>
          <button type="button" className="btn btn-sm" disabled={busy} aria-label={t.remove + " " + (entry.title || entry.uri)}
            onClick={() => change(entry, true)}>{t.remove}</button>
        </li>)}
      </ul> : <p className="help">{t.empty}</p>}
      <form className="flex flex-wrap items-end gap-2" onSubmit={find}>
        <label className="grid gap-1">
          <span>{t.query}</span>
          <input type="search" value={query} onChange={(event) => {
            setQuery(event.target.value);
            setResults([]);
          }} disabled={busy} />
        </label>
        <button className="btn btn-sm" type="submit" disabled={busy || !query.trim()}>{direct ? t.attach : t.search}</button>
      </form>
      {message && <p className="help" role="status">{message}</p>}
      {error && <p className="help" role="alert">{error}</p>}
      {results.length > 0 && <ul className="m-0 list-none space-y-2 p-0">
        {results.map((entry) => <li key={entry.uri} className="flex flex-wrap items-center justify-between gap-2">
          <span className="min-w-0 break-words">{entry.title}</span>
          <button type="button" className="btn btn-sm" aria-label={t.attach + " " + entry.title} onClick={() => change(entry)}
            disabled={busy || items.some((item) => item.uri === entry.uri)}>{t.attach}</button>
        </li>)}
      </ul>}
    </div>
  </Section>;
}
