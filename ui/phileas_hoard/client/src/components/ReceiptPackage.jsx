import React, { useEffect, useState } from "react";
import { Section } from "./ui.jsx";
import PackagePicker from "./PackagePicker.jsx";
import { clock, locale } from "../format.js";

const endpoint = "/api/shipment-receipt-packages";
const copy = {
  es: { title: "Recepciones de este paquete", plans: "Previsto en este paquete", shipment: "Paquete", receipt: "Recepción", link: "Vincular paquete",
    change: "Cambiar paquete", unlink: "Quitar vínculo", loaded: "Paquete vinculado.", removed: "Vínculo quitado.",
    saveError: "No se ha podido guardar el vínculo.", reverseError: "No se han podido consultar las recepciones de este paquete." },
  en: { title: "Receipts in this package", plans: "Expected in this package", shipment: "Package", receipt: "Receipt", link: "Link package",
    change: "Change package", unlink: "Unlink package", loaded: "Package linked.", removed: "Package unlinked.",
    saveError: "Could not save the package link.", reverseError: "Could not load the receipts in this package." },
};

export function ReceiptPackage({ shipment, receipt, lang, reload }) {
  const t = copy[lang] || copy.es;
  const [message, setMessage] = useState("");
  const [busy, setBusy] = useState(false);

  async function save(packageId) {
    setBusy(true);
    setMessage("");
    try {
      const response = await fetch(endpoint, { method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ shipment, receipt: receipt.id, package: packageId }) });
      if (!response.ok) throw new Error();
      await reload();
      setMessage(packageId ? t.loaded : t.removed);
    } catch {
      setMessage(t.saveError);
      return false;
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
      <PackagePicker lang={lang} disabled={busy} onPick={(item) => save(item.shipment)} />
      {receipt.package && <button className="btn btn-sm min-h-11" type="button" disabled={busy}
        onClick={() => void save("")}>{t.unlink}</button>}
      {message && <p role="status">{message}</p>}
    </details>
  </div>;
}

export function PackageReceipts({ shipment, lang }) {
  const t = copy[lang] || copy.es;
  const [data, setData] = useState(null);
  const [error, setError] = useState(false);

  useEffect(() => {
    const job = new AbortController();
    fetch(endpoint + "?" + new URLSearchParams({ shipment }), { signal: job.signal }).then((response) => {
      if (!response.ok) throw new Error();
      return response.json();
    }).then((result) => {
      if (!job.signal.aborted) setData(result);
    }).catch(() => {
      if (!job.signal.aborted) setError(true);
    });
    return () => job.abort();
  }, [shipment]);

  if (!data?.items.length && !data?.plans.length && !error) return null;
  const quantity = new Intl.NumberFormat(locale(lang), { maximumFractionDigits: 12 });
  const amounts = (lines) => lines.map((line) => line.title + " · " + quantity.format(line.quantity) + " " + line.unit).join(", ");
  return <>
    {data?.plans.length > 0 && <Section id="package-plans" title={t.plans}>
      <ul className="panel m-0 list-none space-y-2">
        {data.plans.map((plan) => <li key={plan.order.shipment}>
          <a className="btn-link break-words" href={plan.order.url}>{plan.order.title || t.receipt}</a>
          <p className="help">{amounts(plan.lines)}</p>
        </li>)}
      </ul>
    </Section>}
    {(error || data?.items.length > 0) && <Section id="package-receipts" title={t.title}>
      {error ? <p className="help" role="status">{t.reverseError}</p> :
        <ul className="panel m-0 list-none space-y-2">
          {data.items.map((item) => <li key={item.shipment + ":" + item.receipt}>
            <a className="btn-link break-words" href={item.url}>{item.title || t.receipt}</a>{" · "}
            <time dateTime={item.received_at}>{clock(Date.parse(item.received_at) / 1000, lang)}</time>
            <p className="help">{amounts(item.lines)}</p>
          </li>)}
        </ul>}
    </Section>}
  </>;
}
