import React, { lazy, Suspense, useEffect, useRef, useState } from "react";
import { FamilyLinks, familyRefAddress } from "../../../../shared/Family.jsx";
import { Busy, CopyButton, Section, useLoad } from "./ui.jsx";
import { clock, locale } from "../format.js";
import ReceiptHandoff from "./ReceiptHandoff.jsx";
import PurchaseLineActivity from "./PurchaseLineActivity.jsx";
import { ReceiptPackage } from "./ReceiptPackage.jsx";
import ReceiptInventoryBatch from "./ReceiptInventoryBatch.jsx";
import ReceiptCorrection from "./ReceiptCorrection.jsx";
import InventoryItemForm from "./InventoryItemForm.jsx";
import PurchaseLineForm, { ProjectForm, requestId } from "./PurchaseLineForm.jsx";
import { fillMissingQuantities, localDay } from "./receipt-draft.js";

const PurchasePackagePlans = lazy(() => import("./PurchasePackagePlans.jsx"));

const copy = {
  es: { title: "Líneas del pedido", origin: "Pedido de origen", ordered: "Pedida", received: "Recibida", pending: "Pendiente", surplus: "Recibido de más",
    arrived: "Día de llegada", quantity: "Cantidad de esta entrega", record: "Registrar entrega", receipts: "Entregas registradas",
    fill: "Rellenar cantidades pendientes", loadingPlans: "Cargando paquetes previstos…", returnPending: "Volver a recepciones pendientes",
    returnHistory: "Volver al historial de recepciones", failed: "No se ha podido registrar la entrega. Reinténtalo.", saved: "Entrega registrada.",
    source: "Artículo de origen", lineLink: "Copiar enlace de la línea", loading: "Cargando líneas del pedido…",
    loadError: "No se han podido cargar las líneas del pedido.", retry: "Reintentar", link: "Copiar enlace de la recepción", missingLine: "No se ha encontrado esa línea en el pedido.", missingReceipt: "No se ha encontrado esa recepción en el envío." },
  en: { title: "Order lines", origin: "Original order", ordered: "Ordered", received: "Received", pending: "Pending", surplus: "Received in excess",
    arrived: "Arrival day", quantity: "Quantity in this delivery", record: "Record delivery", receipts: "Recorded deliveries",
    fill: "Fill outstanding quantities", loadingPlans: "Loading expected packages…", returnPending: "Back to pending receipts",
    returnHistory: "Back to receipt history", failed: "Could not record the delivery. Try again.", saved: "Delivery recorded.",
    source: "Original item", lineLink: "Copy line link", loading: "Loading order lines…",
    loadError: "Could not load the order lines.", retry: "Retry", link: "Copy receipt link", missingLine: "That line could not be found in this order.", missingReceipt: "That receipt could not be found in this shipment." },
};

async function load(shipment) {
  const response = await fetch("/api/shipment-purchase-lines?" + new URLSearchParams({ shipment }));
  if (!response.ok) throw new Error();
  return response.json();
}

export default function PurchaseLines({ shipment, lang, focus, receiptId, lineId, focusActivity, pendingPage, historyOrigin }) {
  const t = copy[lang] || copy.es;
  const { data, error: loadError, reload } = useLoad(() => load(shipment), [shipment]);
  const [values, setValues] = useState({});
  const [day, setDay] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(false);
  const [saved, setSaved] = useState(false);
  const attempt = useRef(null);
  const section = useRef(null);
  const activeReceipt = useRef(null);
  const activeLine = useRef(null);
  const number = new Intl.NumberFormat(locale(lang), { maximumFractionDigits: 12 });

  useEffect(() => {
    const refresh = (event) => {
      if (event.detail === shipment) void reload();
    };
    window.addEventListener("shipment-transfer-complete", refresh);
    return () => window.removeEventListener("shipment-transfer-complete", refresh);
  }, [shipment, reload]);
  const order = data?.order;
  const orderKey = order?.key;
  const loaded = !!data;
  const receiptFound = !!receiptId && !!order?.receipts.some((receipt) => receipt.id === receiptId);
  const selectedLine = lineId ? order?.lines.find((line) => line.line_id === lineId) : null;
  const linePending = !!selectedLine?.pending;
  const lineFound = !!selectedLine;
  useEffect(() => {
    if ((!focus && !receiptId && !lineId) || !loaded) return;
    const row = activeLine.current;
    const destination = activeReceipt.current || row || section.current;
    const field = focusActivity ? "[data-line-activity] > summary" : "input[type=number]";
    const target = destination === row ? row?.querySelector(field) || row : destination;
    const frame = requestAnimationFrame(() => {
      target?.focus({ preventScroll: true });
      destination?.scrollIntoView({ block: "start" });
    });
    return () => cancelAnimationFrame(frame);
  }, [focus, orderKey, receiptId, receiptFound, lineId, lineFound, linePending, focusActivity, loaded]);
  if (!data) return focusActivity && <div role={loadError ? "alert" : "status"} className="help">
    {loadError ? t.loadError : t.loading}{" "}
    {loadError && <button className="btn-link" type="button" onClick={reload}>{t.retry}</button>}
  </div>;

  const lines = (order?.lines || []).filter((line) => line.pending > 0).map((line) => ({ line_id: line.line_id, quantity: Number(values[line.line_id]) || 0 }))
    .filter((line) => line.quantity > 0);
  const canFill = order?.lines.some((line) => line.pending > 0 && !values[line.line_id]);
  const draftForm = "receipt-draft-" + shipment;
  const returnQuery = new URLSearchParams({ page: pendingPage || "1", shipment });
  if (lineId) returnQuery.set("line", lineId);
  const back = pendingPage && "/#pending-receipts?" + returnQuery;
  const historyQuery = historyOrigin && new URLSearchParams({
    q: historyOrigin.history_q, view: historyOrigin.history_view, page: historyOrigin.history_page, shipment, receipt: receiptId,
  });
  if (historyOrigin?.history_package) historyQuery.set("package", historyOrigin.history_package);
  const historyBack = historyQuery && "/#receipt-history?" + historyQuery;
  const historySuffix = historyOrigin ? "&" + new URLSearchParams(historyOrigin) : "";

  async function record(event) {
    event.preventDefault();
    if (!lines.length || busy) return;
    const draft = JSON.stringify([lines, day]);
    if (attempt.current?.draft !== draft) {
      attempt.current = { draft, id: requestId("receipt") };
    }
    setBusy(true);
    setError(false);
    setSaved(false);
    try {
      const response = await fetch("/api/shipment-purchase-receipts", {
        method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ shipment, request_id: attempt.current.id, lines, received_on: day || undefined }),
      });
      if (!response.ok || (await response.json()).status !== "done") throw new Error();
      await reload();
      setValues({});
      setDay("");
      attempt.current = null;
      setSaved(true);
    } catch {
      setError(true);
    } finally {
      setBusy(false);
    }
  }

  return <div ref={section} tabIndex={-1} aria-labelledby="purchase-lines">
    {back && <a className="btn-link inline-flex min-h-11 items-center" href={back}>{t.returnPending}</a>}
    {historyBack && <a className="btn-link inline-flex min-h-11 items-center" href={historyBack}>{t.returnHistory}</a>}
    <Section id="purchase-lines" title={t.title}>
    <div className="panel space-y-3">
      {receiptId && !receiptFound && <p className="help" role="status">{t.missingReceipt}</p>}
      {lineId && !lineFound && <p className="help" role="status">{t.missingLine}</p>}
      {order && order.origin.uri !== "hoard://hermes/shipment/" + encodeURIComponent(shipment) &&
        <p className="help">{t.origin} <FamilyLinks className="break-all" lang={lang}>{order.origin.uri}</FamilyLinks></p>}
      <PurchaseLineForm shipment={shipment} currency={order?.currency || data.currency} hasOrder={!!order} lang={lang} reload={reload} />
      {order && <ProjectForm shipment={shipment} order={order} lang={lang} reload={reload} />}
      {order && <>
      <form id={draftForm} onSubmit={record}>
        {canFill && <button type="button" className="btn btn-sm min-h-11" disabled={busy}
          onClick={() => setValues((draft) => fillMissingQuantities(order.lines, draft))}>{t.fill}</button>}
      </form>
        {order.lines.map((line) => <div key={line.line_id} id={"line:" + line.line_id} className="space-y-1 scroll-mt-24"
          ref={line.line_id === lineId ? activeLine : undefined} tabIndex={line.line_id === lineId ? -1 : undefined}
          data-hoard-arrived={line.line_id === lineId && !receiptFound ? "" : undefined}>
          <strong className="break-words">{line.title || line.line_id}</strong>{" "}
          <CopyButton text={familyRefAddress(line.reference)} label={t.lineLink} />
          {line.item.uri !== line.reference.uri && <p className="help">{t.source} · <FamilyLinks className="break-all" lang={lang}>
            {familyRefAddress(line.item)}
          </FamilyLinks></p>}
          <dl className="flex flex-wrap gap-x-6 gap-y-2">
            {[[t.ordered, line.quantity], [t.received, line.received], [t.pending, line.pending]].map(([label, amount]) =>
              <div key={label}><dt className="help">{label}</dt><dd className="m-0">{number.format(amount)} {line.unit}</dd></div>)}
            {line.extra_received > 0 && <div><dt className="help">{t.surplus}</dt><dd className="m-0">{number.format(line.extra_received)} {line.unit}</dd></div>}
          </dl>
          {line.pending > 0 && <label className="flex flex-wrap items-center gap-2">
            <span>{t.quantity} · {line.title || line.line_id}</span>
            <input type="number" step="any" min="0" form={draftForm} value={values[line.line_id] ?? ""} disabled={busy}
              onChange={(event) => setValues({ ...values, [line.line_id]: event.target.value })} />
          </label>}
          <PurchaseLineActivity line={line} lang={lang} number={number} focused={focusActivity && line.line_id === lineId}
            shipment={shipment} reload={reload} />
          <InventoryItemForm shipment={shipment} line={line} lang={lang} reload={reload} />
        </div>)}
        {lines.length > 0 && <label className="flex flex-wrap items-center gap-2">
          <span>{t.arrived}</span>
          <input type="date" form={draftForm} value={day} max={localDay()} disabled={busy} onChange={(event) => setDay(event.target.value)} />
        </label>}
        {order.lines.some((line) => line.pending > 0) && <Busy type="submit" form={draftForm} className="btn btn-sm"
          busy={busy} disabled={!lines.length}>{t.record}</Busy>}
      <Suspense fallback={<p className="help" role="status">{t.loadingPlans}</p>}>
        <PurchasePackagePlans shipment={shipment} order={order} lang={lang} reload={reload} />
      </Suspense>
      {saved && <p className="help" role="status">{t.saved}</p>}
      {error && <p className="help" role="alert">{t.failed}</p>}
      {order.receipts.length > 0 && <div>
        <h3>{t.receipts}</h3>
        {order.receipts.filter((receipt) => receipt.lines.some((line) => line.quantity > 0)).length > 1 &&
          <ReceiptInventoryBatch shipment={shipment} lang={lang} reload={reload} />}
        <ul className="space-y-2 m-0 list-none p-0">
          {order.receipts.map((receipt) => <li key={receipt.id} id={"receipt:" + receipt.id} className="help scroll-mt-24"
            ref={receipt.id === receiptId ? activeReceipt : undefined} tabIndex={-1}
            aria-current={receipt.id === receiptId ? "location" : undefined}
            data-hoard-arrived={receipt.id === receiptId ? "" : undefined}>
            <a className="btn-link" href={receipt.url + (pendingPage ? "&pending_page=" + encodeURIComponent(pendingPage) : "") + (lineId ? "&line=" + encodeURIComponent(lineId) : "") + historySuffix}>
              <time dateTime={receipt.received_at}>{clock(Date.parse(receipt.received_at) / 1000, lang)}</time>
            </a>{" "}
            <CopyButton text={new URL(receipt.url, window.location.origin).href} label={t.link} />{" · "}
            {receipt.lines.map((line) => (line.title || line.line_id) + " · " + number.format(line.quantity) + " " + line.unit).join(", ")}
            <ReceiptPackage shipment={shipment} receipt={receipt} lang={lang} reload={reload} />
            <ReceiptHandoff shipment={shipment} receipt={receipt} currency={order.currency} lang={lang}
              onSaved={reload} />
            <ReceiptCorrection shipment={shipment} receipt={receipt} lang={lang} reload={reload} />
          </li>)}
        </ul>
      </div>}
      </>}
    </div>
    </Section>
  </div>;
}
