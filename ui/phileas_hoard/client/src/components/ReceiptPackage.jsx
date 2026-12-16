import React, { useEffect, useRef, useState } from "react";
import { FamilyLinks, familyRefAddress } from "../../../../shared/Family.jsx";
import { Busy, Section } from "./ui.jsx";
import ReceiptInventoryBatch from "./ReceiptInventoryBatch.jsx";
import { ReceiptLedgerHandoff } from "./ReceiptHandoff.jsx";
import { requestId } from "./PurchaseLineForm.jsx";
import PackagePicker from "./PackagePicker.jsx";
import { clock, locale } from "../format.js";
import { localDay } from "./receipt-draft.js";

const endpoint = "/api/shipment-receipt-packages";
const copy = {
  es: { title: "Recepciones de este paquete", plans: "Previsto en este paquete", shipment: "Paquete", receipt: "Recepción", link: "Vincular paquete",
    change: "Cambiar paquete", unlink: "Quitar vínculo", loaded: "Paquete vinculado.", removed: "Vínculo quitado.",
    saveError: "No se ha podido guardar el vínculo.", reverseError: "No se han podido consultar las recepciones de este paquete.",
    receive: "Registrar lo previsto", remaining: "Por recibir", receivedAll: "Previsión recibida", received: "Recibido",
    partial: "Registrar otras cantidades", arrived: "Día de llegada", amount: "Cantidad recibida", savePartial: "Registrar estas cantidades", inventory: "Inventario",
    today: "Volver a Hoy", receiptHistory: "Ver historial del paquete", loadingPlans: "Cargando previsión…", emptyPlans: "Este paquete no tiene previsiones.",
    recorded: "Recepción registrada.", recordError: "No se ha podido registrar la recepción. Reinténtalo." },
  en: { title: "Receipts in this package", plans: "Expected in this package", shipment: "Package", receipt: "Receipt", link: "Link package",
    change: "Change package", unlink: "Unlink package", loaded: "Package linked.", removed: "Package unlinked.",
    saveError: "Could not save the package link.", reverseError: "Could not load the receipts in this package.",
    receive: "Record expected delivery", remaining: "Still to receive", receivedAll: "Expected delivery received", received: "Received",
    partial: "Record different quantities", arrived: "Arrival day", amount: "Received quantity", savePartial: "Record these quantities", inventory: "Inventory",
    today: "Back to Today", receiptHistory: "View package history", loadingPlans: "Loading expected delivery…", emptyPlans: "This package has no expected deliveries.",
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

function PackageQuantities({ plan, t, busy, onRecord }) {
  const [values, setValues] = useState({});
  const [day, setDay] = useState("");
  const lines = Object.entries(values).map(([line_id, value]) => ({ line_id, quantity: Number(value) }))
    .filter((line) => line.quantity > 0);

  async function submit(event) {
    event.preventDefault();
    if (busy || !lines.length) return;
    if (await onRecord(lines, day)) {
      setValues({});
      setDay("");
    }
  }

  return <details>
    <summary className="font-semibold">{t.partial}</summary>
    <form className="space-y-2 py-2" onSubmit={submit}>
      {plan.lines.map((line) => <label key={line.line_id} className="flex flex-wrap items-center gap-2">
        <span>{t.amount} · {line.title} ({line.unit})</span>
        <input type="number" step="any" min="0" value={values[line.line_id] ?? ""} disabled={busy}
          onChange={(event) => setValues({ ...values, [line.line_id]: event.target.value })} />
      </label>)}
      <label className="flex flex-wrap items-center gap-2">
        <span>{t.arrived}</span>
        <input type="date" value={day} max={localDay()} disabled={busy} onChange={(event) => setDay(event.target.value)} />
      </label>
      <Busy className="btn btn-sm min-h-11" type="submit" busy={busy} disabled={!lines.length}>{t.savePartial}</Busy>
    </form>
  </details>;
}

async function loadPackage(shipment, signal) {
  const response = await fetch(endpoint + "?" + new URLSearchParams({ shipment }), { signal });
  if (!response.ok) throw new Error();
  return response.json();
}

export function PackageReceipts({ shipment, lang, focusPlans = false }) {
  const t = copy[lang] || copy.es;
  const [data, setData] = useState(null);
  const [error, setError] = useState(false);
  const [busy, setBusy] = useState("");
  const [message, setMessage] = useState("");
  const attempts = useRef(new Map());
  const plansSection = useRef(null);

  useEffect(() => {
    const job = new AbortController();
    loadPackage(shipment, job.signal).then((result) => {
      if (!job.signal.aborted) setData(result);
    }).catch(() => {
      if (!job.signal.aborted) setError(true);
    });
    return () => job.abort();
  }, [shipment]);

  const plansLoaded = !!data || error;
  useEffect(() => {
    if (!focusPlans || !plansLoaded) return;
    const frame = requestAnimationFrame(() => {
      plansSection.current?.focus({ preventScroll: true });
      plansSection.current?.scrollIntoView({ block: "start" });
    });
    return () => cancelAnimationFrame(frame);
  }, [focusPlans, plansLoaded]);

  async function record(order, lines, day) {
    if (busy) return false;
    const draft = { shipment: order, package: shipment, lines, received_on: day || undefined };
    const signature = JSON.stringify(draft);
    if (attempts.current.get(order)?.signature !== signature) {
      attempts.current.set(order, { signature, id: requestId("package-receipt") });
    }
    setBusy(order);
    setMessage("");
    try {
      const response = await fetch("/api/shipment-package-plans/receive", {
        method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ ...draft, request_id: attempts.current.get(order).id }),
      });
      if (!response.ok) throw new Error();
      const result = await response.json();
      if (result.status !== "done" && result.code !== "no_pending_package_lines") throw new Error();
      setData(await loadPackage(shipment));
      setMessage(result.status === "done" ? t.recorded : t.receivedAll);
      attempts.current.delete(order);
      return result.status === "done";
    } catch {
      setMessage(t.recordError);
      return false;
    } finally {
      setBusy("");
    }
  }

  if (!data?.items.length && !data?.plans.length && !error && !focusPlans) return null;
  const quantity = new Intl.NumberFormat(locale(lang), { maximumFractionDigits: 12 });
  const amounts = (lines, field = "quantity") => lines.map((line) => line.title + " · " + quantity.format(line[field]) + " " + line.unit).join(", ");
  const lineLinks = (lines) => <ul className="m-0 list-none space-y-0.5 p-0">
    {lines.map((line) => <li key={line.line_id}>
      <a className="btn-link break-words" href={line.url}>{line.title} · {quantity.format(line.quantity)} {line.unit}</a>
    </li>)}
  </ul>;
  const orders = new Map((data?.items || []).map((item) => [item.shipment, item.title || t.receipt]));
  const refresh = async () => setData(await loadPackage(shipment));
  return <>
    {(focusPlans || data?.plans.length > 0) && <div ref={plansSection} className="scroll-mt-24"
      aria-labelledby="package-plans" tabIndex={focusPlans ? -1 : undefined} data-hoard-arrived={focusPlans ? "" : undefined}>
      {focusPlans && <a className="btn-link inline-flex min-h-11 items-center" href="/#today">{t.today}</a>}
      <Section id="package-plans" title={t.plans}>
        {data?.plans.length ? <ul className="panel m-0 list-none space-y-2">
          {data.plans.map((plan) => {
            const pending = plan.lines.filter((line) => line.remaining > 0);
            const received = plan.lines.filter((line) => line.received > 0);
            return <li key={plan.order.shipment} className="space-y-1">
              <a className="btn-link break-words" href={plan.order.url}>{plan.order.title || t.receipt}</a>
              {lineLinks(plan.lines)}
              {received.length > 0 && <p className="help">{t.received} · {amounts(received, "received")}</p>}
              {pending.length > 0 ? <>
                <p className="help">{t.remaining} · {amounts(pending, "remaining")}</p>
                <Busy className="btn btn-sm min-h-11" type="button" disabled={!!busy}
                  busy={busy === plan.order.shipment} onClick={() => void record(plan.order.shipment)}>{t.receive}</Busy>
              </> : <p className="help">{t.receivedAll}</p>}
              <PackageQuantities plan={plan} t={t} busy={!!busy} onRecord={(lines, day) => record(plan.order.shipment, lines, day)} />
            </li>;
          })}
        </ul> : <p className="help" role="status">{error ? t.reverseError : data ? t.emptyPlans : t.loadingPlans}</p>}
        {message && <p className="help" role="status">{message}</p>}
      </Section>
    </div>}
    {((error && !focusPlans) || data?.items.length > 0) && <Section id="package-receipts" title={t.title}>
      {error ? <p className="help" role="status">{t.reverseError}</p> : <>
        <a className="btn-link inline-flex min-h-11 items-center" href={"/#receipt-history?" + new URLSearchParams({ package: shipment })}>
          {t.receiptHistory}
        </a>
        <ul className="panel m-0 list-none space-y-2">
          {data.items.map((item) => <li key={item.shipment + ":" + item.receipt}>
            <a className="btn-link break-words" href={item.url}>{item.title || t.receipt}</a>{" · "}
            <time dateTime={item.received_at}>{clock(Date.parse(item.received_at) / 1000, lang)}</time>
            {lineLinks(item.lines)}
            {item.inventory.map((ref) => {
              const address = familyRefAddress(ref);
              return <p className="help" key={address}>{t.inventory} · <FamilyLinks className="break-all" lang={lang}>{address}</FamilyLinks></p>;
            })}
            <ReceiptLedgerHandoff shipment={item.shipment} receipt={{ id: item.receipt, lines: item.lines, handoffs: item.ledger }}
              currency={item.currency} lang={lang} onSaved={refresh} />
          </li>)}
        </ul>
        {[...orders].map(([order, title]) => <ReceiptInventoryBatch key={order} shipment={order} packageId={shipment}
          orderLabel={orders.size > 1 ? title : ""} lang={lang} reload={refresh} />)}
      </>}
    </Section>}
  </>;
}
