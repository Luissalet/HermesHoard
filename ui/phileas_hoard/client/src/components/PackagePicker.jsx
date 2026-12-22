import React, { useState } from "react";
import { Busy } from "./ui.jsx";

const copy = {
  es: { label: "Nombre o número de seguimiento", search: "Buscar paquete", shipment: "Paquete",
    empty: "No hay paquetes que coincidan.", error: "No se han podido buscar los paquetes." },
  en: { label: "Name or tracking number", search: "Find package", shipment: "Package",
    empty: "No packages match your search.", error: "Could not search for packages." },
};

export default function PackagePicker({ lang, disabled, onPick }) {
  const t = copy[lang] || copy.es;
  const [query, setQuery] = useState("");
  const [results, setResults] = useState(null);
  const [error, setError] = useState(false);
  const [searching, setSearching] = useState(false);

  async function search(event) {
    event.preventDefault();
    if (!query.trim() || searching || disabled) return;
    setSearching(true);
    setResults(null);
    setError(false);
    try {
      const params = new URLSearchParams({ query: query.trim(), kind: "shipment" });
      const response = await fetch("/api/search?" + params);
      if (!response.ok) throw new Error();
      const data = await response.json();
      setResults(data.items.filter((item) => item.kind === "shipment"));
    } catch {
      setError(true);
    } finally {
      setSearching(false);
    }
  }

  return <>
    <form className="flex flex-wrap items-end gap-2 py-2" onSubmit={search}>
      <label className="grid min-w-0 gap-1">
        <span>{t.label}</span>
        <input type="search" value={query} onChange={(event) => setQuery(event.target.value)} disabled={disabled || searching} />
      </label>
      <Busy className="btn btn-sm min-h-11" type="submit" busy={searching} disabled={disabled || !query.trim()}>{t.search}</Busy>
    </form>
    {error && <p role="status">{t.error}</p>}
    {results?.length === 0 && <p role="status">{t.empty}</p>}
    {results?.length > 0 && <ul className="m-0 list-none space-y-1 p-0">
      {results.map((item) => <li key={item.uri}>
        <button type="button" className="btn btn-sm min-h-11 max-w-full break-words" disabled={disabled} onClick={async () => {
          const picked = await onPick({ shipment: decodeURIComponent(item.uri.split("/").at(-1)), title: item.title, url: item.url });
          if (picked !== false) setResults(null);
        }}>
          {[...new Set([item.title || t.shipment, item.preview?.tracking_number, item.preview?.context])].filter(Boolean).join(" · ")}
        </button>
      </li>)}
    </ul>}
  </>;
}
