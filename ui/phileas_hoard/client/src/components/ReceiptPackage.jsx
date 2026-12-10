import React, { useEffect, useState } from "react";
import { Busy, Section } from "./ui.jsx";
import { clock, locale } from "../format.js";

const endpoint = "/api/shipment-receipt-packages";
const copy = {
  es: { title: "Recepciones de este paquete", shipment: "Paquete", receipt: "Recepción", link: "Vincular paquete",
    change: "Cambiar paquete", unlink: "Quitar vínculo", label: "Nombre o número de seguimiento", search: "Buscar paquete",
    empty: "No hay paquetes que coincidan.", loaded: "Paquete vinculado.", removed: "Vínculo quitado.",
    searchError: "No se han podido buscar los paquetes.", saveError: "No se ha podido guardar el vínculo.",
    reverseError: "No se han podido consultar las recepciones de este paquete." },
  en: { title: "Receipts in this package", shipment: "Package", receipt: "Receipt", link: "Link package",
    change: "Change package", unlink: "Unlink package", label: "Name or tracking number", search: "Find package",
    empty: "No packages match your search.", loaded: "Package linked.", removed: "Package unlinked.",
    searchError: "Could not search for packages.", saveError: "Could not save the package link.",
    reverseError: "Could not load the receipts in this package." },
};

export function ReceiptPackage({ shipment, receipt, lang, reload }) {
  const t = copy[lang] || copy.es;
  const [query, setQuery] = useState("");
  const [results, setResults] = useState(null);
  const [message, setMessage] = useState("");
  const [busy, setBusy] = useState(false);
  const [searching, setSearching] = useState(false);

  async function search(event) {
    event.preventDefault();
    if (!query.trim() || searching || busy) return;
    setSearching(true);
    setResults(null);
    setMessage("");
    try {
      const params = new URLSearchParams({ query: query.trim(), kind: "shipment" });
      const response = await fetch("/api/search?" + params);
      if (!response.ok) throw new Error();
      const data = await response.json();
      setResults(data.items.filter((item) => item.kind === "shipment"));
    } catch {
      setMessage(t.searchError);
    } finally {
      setSearching(false);
    }
  }

  async function save(packageId) {
    setBusy(true);
    setMessage("");
    try {
      const response = await fetch(endpoint, { method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ shipment, receipt: receipt.id, package: packageId }) });
      if (!response.ok) throw new Error();
      await reload();
      setResults(null);
      setMessage(packageId ? t.loaded : t.removed);
    } catch {
      setMessage(t.saveError);
    } finally {
      setBusy(false);
    }
  }

  return <div className="space-y-1">
    {receipt.package && <p>{t.shipment} · <a className="btn-link break-words" href={receipt.package.url}>
      {receipt.package.title || t.shipment}
    </a></p>}
    <details>
      <summary className="font-semibold">{receipt.package ? t.change : t.link}</summary>
      <form className="flex flex-wrap items-end gap-2 py-2" onSubmit={search}>
        <label className="grid min-w-0 gap-1">
          <span>{t.label}</span>
          <input type="search" value={query} onChange={(event) => setQuery(event.target.value)} disabled={busy || searching} />
        </label>
        <Busy className="btn btn-sm min-h-11" type="submit" busy={searching} disabled={busy || !query.trim()}>{t.search}</Busy>
      </form>
      {results?.length === 0 && <p role="status">{t.empty}</p>}
      {results?.length > 0 && <ul className="m-0 list-none space-y-1 p-0">
        {results.map((item) => <li key={item.uri}>
          <button type="button" className="btn btn-sm min-h-11 max-w-full break-words" disabled={busy} onClick={() =>
            void save(decodeURIComponent(item.uri.split("/").at(-1)))}>
            {[...new Set([item.title || t.shipment, item.preview?.tracking_number, item.preview?.context])].filter(Boolean).join(" · ")}
          </button>
        </li>)}
      </ul>}
      {receipt.package && <button className="btn btn-sm min-h-11" type="button" disabled={busy}
        onClick={() => void save("")}>{t.unlink}</button>}
      {message && <p role="status">{message}</p>}
    </details>
  </div>;
}

export function PackageReceipts({ shipment, lang }) {
  const t = copy[lang] || copy.es;
  const [items, setItems] = useState([]);
  const [error, setError] = useState(false);

  useEffect(() => {
    const job = new AbortController();
    fetch(endpoint + "?" + new URLSearchParams({ shipment }), { signal: job.signal }).then((response) => {
      if (!response.ok) throw new Error();
      return response.json();
    }).then((result) => {
      if (!job.signal.aborted) setItems(result.items);
    }).catch(() => {
      if (!job.signal.aborted) setError(true);
    });
    return () => job.abort();
  }, [shipment]);

  if (!items.length && !error) return null;
  const quantity = new Intl.NumberFormat(locale(lang), { maximumFractionDigits: 12 });
  return <Section id="package-receipts" title={t.title}>
    {error ? <p className="help" role="status">{t.reverseError}</p> :
      <ul className="panel m-0 list-none space-y-2">
        {items.map((item) => <li key={item.shipment + ":" + item.receipt}>
          <a className="btn-link break-words" href={item.url}>{item.title || t.receipt}</a>{" · "}
          <time dateTime={item.received_at}>{clock(Date.parse(item.received_at) / 1000, lang)}</time>
          <p className="help">{item.lines.map((line) => line.title + " · " + quantity.format(line.quantity) + " " + line.unit).join(", ")}</p>
        </li>)}
      </ul>}
  </Section>;
}
