import React, { useEffect, useRef, useState } from "react";
import { Busy, Section } from "./ui.jsx";
import { requestId } from "./PurchaseLineForm.jsx";
import PackagePicker from "./PackagePicker.jsx";
import { clock, locale } from "../format.js";

const endpoint = "/api/shipment-receipt-packages";
const copy = {
  es: { title: "Recepciones de este paquete", plans: "Previsto en este paquete", shipment: "Paquete", receipt: "Recepción", link: "Vincular paquete",
    change: "Cambiar paquete", unlink: "Quitar vínculo", loaded: "Paquete vinculado.", removed: "Vínculo quitado.",
    saveError: "No se ha podido guardar el vínculo.", reverseError: "No se han podido consultar las recepciones de este paquete.",
    receive: "Registrar lo previsto", remaining: "Por recibir", receivedAll: "Previsión recibida",
    recorded: "Recepción registrada.", recordError: "No se ha podido registrar la recepción. Reinténtalo." },
  en: { title: "Receipts in this package", plans: "Expected in this package", shipment: "Package", receipt: "Receipt", link: "Link package",
    change: "Change package", unlink: "Unlink package", loaded: "Package linked.", removed: "Package unlinked.",
    saveError: "Could not save the package link.", reverseError: "Could not load the receipts in this package.",
    receive: "Record expected delivery", remaining: "Still to receive", receivedAll: "Expected delivery received",
    recorded: "Delivery recorded.", recordError: "Could not record the delivery. Try again." },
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

async function loadPackage(shipment, signal) {
  const response = await fetch(endpoint + "?" + new URLSearchParams({ shipment }), { signal });
  if (!response.ok) throw new Error();
  return response.json();
}

export function PackageReceipts({ shipment, lang }) {
  const t = copy[lang] || copy.es;
  const [data, setData] = useState(null);
  const [error, setError] = useState(false);
  const [busy, setBusy] = useState("");
  const [message, setMessage] = useState("");
  const attempts = useRef(new Map());

  useEffect(() => {
    const job = new AbortController();
    loadPackage(shipment, job.signal).then((result) => {
      if (!job.signal.aborted) setData(result);
    }).catch(() => {
      if (!job.signal.aborted) setError(true);
    });
    return () => job.abort();
  }, [shipment]);

  async function record(order) {
    if (busy) return;
    if (!attempts.current.has(order)) attempts.current.set(order, requestId("package-receipt"));
    setBusy(order);
    setMessage("");
    try {
      const response = await fetch("/api/shipment-package-plans/receive", {
        method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ shipment: order, package: shipment, request_id: attempts.current.get(order) }),
      });
      if (!response.ok) throw new Error();
      const result = await response.json();
      if (result.status !== "done" && result.code !== "no_pending_package_lines") throw new Error();
      setData(await loadPackage(shipment));
      setMessage(result.status === "done" ? t.recorded : t.receivedAll);
      attempts.current.delete(order);
    } catch {
      setMessage(t.recordError);
    } finally {
      setBusy("");
    }
  }

  if (!data?.items.length && !data?.plans.length && !error) return null;
  const quantity = new Intl.NumberFormat(locale(lang), { maximumFractionDigits: 12 });
  const amounts = (lines, field = "quantity") => lines.map((line) => line.title + " · " + quantity.format(line[field]) + " " + line.unit).join(", ");
  return <>
    {data?.plans.length > 0 && <Section id="package-plans" title={t.plans}>
      <ul className="panel m-0 list-none space-y-2">
        {data.plans.map((plan) => {
          const pending = plan.lines.filter((line) => line.remaining > 0);
          return <li key={plan.order.shipment} className="space-y-1">
            <a className="btn-link break-words" href={plan.order.url}>{plan.order.title || t.receipt}</a>
            <p className="help">{amounts(plan.lines)}</p>
            {pending.length > 0 ? <>
              <p className="help">{t.remaining} · {amounts(pending, "remaining")}</p>
              <Busy className="btn btn-sm min-h-11" type="button" disabled={!!busy}
                busy={busy === plan.order.shipment} onClick={() => void record(plan.order.shipment)}>{t.receive}</Busy>
            </> : <p className="help">{t.receivedAll}</p>}
          </li>;
        })}
      </ul>
      {message && <p className="help" role="status">{message}</p>}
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
