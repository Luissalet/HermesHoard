import React, { useEffect, useRef, useState } from "react";

const copy = {
  es: { inventory: "Ubicación de la despensa o el inventario", ledger: "Movimiento del libro de cuentas",
    project: "Proyecto de Atlas", document: "Justificante (opcional)", inventory_item: "Artículo del inventario o la despensa",
    search: "Buscar destino", searchItem: "Buscar artículo",
    searchDocument: "Buscar justificante", label: "Nombre o dirección",
    revision: "Revisión, si no consta en la memoria", loading: "Buscando en la memoria…",
    empty: "No hay destinos que coincidan.", error: "No se ha podido buscar en la memoria. Reinténtalo." },
  en: { inventory: "Pantry or inventory location", ledger: "Ledger movement", project: "Atlas project",
    document: "Supporting document (optional)", inventory_item: "Inventory or pantry item", search: "Find destination",
    searchItem: "Find item", searchDocument: "Find supporting document",
    label: "Name or address", revision: "Revision, if unavailable in memory",
    loading: "Searching family memory…", empty: "No matching destinations.", error: "Could not search family memory. Try again." },
};

export default function FamilyDestination({ shipment, kind, value, onChange, lang, disabled, endpoint = "/api/shipment-destinations" }) {
  const t = copy[lang] || copy.es;
  const [query, setQuery] = useState(value?.uri || "");
  const [picked, setPicked] = useState(null);
  const [records, setRecords] = useState([]);
  const [state, setState] = useState("");
  const request = useRef(null);
  const searchLabel = { document: t.searchDocument, inventory_item: t.searchItem }[kind] || t.search;
  useEffect(() => () => request.current?.abort(), []);

  function edit(text) {
    request.current?.abort();
    setQuery(text);
    setPicked(null);
    setRecords([]);
    setState("");
    onChange(text.trim().startsWith("hoard://") ? { uri: text.trim(), revision: "" } : null);
  }

  async function find() {
    request.current?.abort();
    const job = new AbortController();
    request.current = job;
    setState("loading");
    setRecords([]);
    try {
      const params = new URLSearchParams({ kind, query: query.trim() });
      if (shipment) params.set("shipment", shipment);
      const response = await fetch(endpoint + "?" + params, { signal: job.signal });
      if (!response.ok) throw new Error();
      const { items } = await response.json();
      if (job.signal.aborted) return;
      setRecords(items);
      setState(items.length ? "" : "empty");
    } catch {
      if (!job.signal.aborted) setState("error");
    }
  }

  function choose(record) {
    setPicked(record);
    setQuery(record.ref.uri);
    setRecords([]);
    onChange(record.ref);
  }

  return <div className="min-w-0 w-full space-y-2">
    <div className="flex flex-wrap items-end gap-2">
      <label className="grid min-w-0 gap-1">
        <span>{t[kind]}</span>
        <input value={query} placeholder={t.label} onChange={(event) => edit(event.target.value)} disabled={disabled}
          onKeyDown={(event) => {
            if (event.key === "Enter" && !value?.uri && query.trim()) {
              event.preventDefault();
              void find();
            }
          }} />
      </label>
      {!value?.uri && <button type="button" className="btn btn-sm" onClick={find}
        disabled={disabled || !query.trim() || state === "loading"}>{searchLabel}</button>}
      {value?.uri && !picked?.ref.revision && <label className="grid min-w-0 gap-1">
        <span>{t.revision}</span>
        <input value={value.revision} onChange={(event) => onChange({ ...value, revision: event.target.value })} disabled={disabled} />
      </label>}
    </div>
    {picked && <p className="help break-words">{picked.title} · {picked.app}</p>}
    {state && <p className="help" role={state === "error" ? "alert" : "status"}>{t[state]}</p>}
    {records.length > 0 && <ul className="m-0 list-none space-y-1 p-0">
      {records.map((record) => <li key={record.ref.uri}>
        <button type="button" className="btn btn-sm max-w-full break-words" onClick={() => choose(record)}>
          {record.title} · {record.app}
        </button>
      </li>)}
    </ul>}
  </div>;
}
