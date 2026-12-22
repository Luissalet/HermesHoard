import React, { useState } from "react";
import { FamilyLinks, familyRefAddress } from "../../../../shared/Family.jsx";
import { Busy } from "./ui.jsx";
import { locale, money } from "../format.js";
import FamilyDestination from "./FamilyDestination.jsx";
import { receiptOutcome } from "./receipt-result.js";

const copy = {
  es: { inventory: "Enviar a inventario", ledger: "Conciliar movimiento", paid: "Pagado",
    pending: "El destino sigue procesando el envío.", check: "Consultar de nuevo", saved: "Envío confirmado",
    missing: "Indica la revisión de la ficha de destino.", project: "Asocia un proyecto al pedido para enviar la recepción.",
    document: "Justificante", documentRevision: "Indica la revisión del justificante.",
    inventoryOutcome: "Inventario", ledgerOutcome: "Conciliación", applied: "Cantidades aplicadas",
    noApplied: "No se han aplicado cantidades.", matched: "Importe conciliado", remaining: "Importe por conciliar",
    noReceived: "La recepción figura con cantidad cero en todas las líneas.",
    failed: "No se ha podido completar el envío. Reinténtalo.", refused: "El destino no ha aceptado el envío. Revisa los datos.",
    amount_exceeds_movement: "El importe supera lo que queda por conciliar en ese movimiento.", currency_mismatch: "El movimiento está en otra moneda.",
    expense_not_found: "Ese movimiento ya no existe o no es un gasto.", unknown_place: "Esa ubicación ya no existe.", not_found: "Esa ubicación ya no existe." },
  en: { inventory: "Send to inventory", ledger: "Reconcile movement", paid: "Paid",
    pending: "The destination is still processing the delivery.", check: "Check again", saved: "Delivery confirmed",
    missing: "Enter the revision of the destination record.", project: "Link a project to the order to send the receipt.",
    document: "Supporting document", documentRevision: "Enter the supporting document revision.",
    inventoryOutcome: "Inventory", ledgerOutcome: "Reconciliation", applied: "Applied quantities",
    noApplied: "No quantities applied.", matched: "Matched amount", remaining: "Amount left to reconcile",
    noReceived: "All quantities in this receipt are zero.",
    failed: "Could not complete the delivery. Try again.", refused: "The destination refused the request. Check the details.",
    amount_exceeds_movement: "The amount is more than what is left to reconcile on that movement.", currency_mismatch: "The movement is in another currency.",
    expense_not_found: "That movement no longer exists or is not an expense.", unknown_place: "That location no longer exists.", not_found: "That location no longer exists." },
};

function Outcome({ handoff, receipt, ledger, currency, lang, scale, t }) {
  const { amounts, applied } = receiptOutcome(handoff.details, receipt.lines, scale);
  const quantity = new Intl.NumberFormat(locale(lang), { maximumFractionDigits: 12 });
  return <div className="space-y-1" data-receipt-outcome={handoff.operation}>
    <p><strong>{ledger ? t.ledgerOutcome : t.inventoryOutcome}</strong> · {t.saved} ·{" "}
      <FamilyLinks className="break-all" lang={lang}>{familyRefAddress(handoff.result)}</FamilyLinks>
    </p>
    {handoff.document && <p>{t.document} · <FamilyLinks className="break-all" lang={lang}>{familyRefAddress(handoff.document)}</FamilyLinks></p>}
    {ledger && (amounts.matched !== null || amounts.remaining !== null) && <dl className="flex flex-wrap gap-x-6 gap-y-1">
      {Object.entries(amounts).filter(([, amount]) => amount !== null).map(([field, amount]) =>
        <div key={field}><dt>{t[field]}</dt><dd className="m-0 num">{money(amount, currency, lang)}</dd></div>)}
    </dl>}
    {!ledger && applied && (applied.length ? <div>
      <p>{t.applied}</p>
      <ul className="m-0 list-none p-0">
        {applied.map((line, index) => <li key={line.line_id + ":" + index}>
          {line.title} · {quantity.format(line.quantity)} {line.unit}
        </li>)}
      </ul>
    </div> : <p>{t.noApplied}</p>)}
  </div>;
}

function Action({ shipment, receipt, currency, lang, ledger, onSaved }) {
  const t = copy[lang] || copy.es;
  const [target, setTarget] = useState(null);
  const [document, setDocument] = useState(null);
  const [payments, setPayments] = useState({});
  const [state, setState] = useState("");
  const [busy, setBusy] = useState(false);
  let digits = 2;
  try { digits = new Intl.NumberFormat(locale(lang), { style: "currency", currency }).resolvedOptions().maximumFractionDigits; }
  catch { /* Older records can contain a currency label instead of a code. */ }
  const scale = 10 ** digits;
  const operation = ledger ? "reconcile_purchase" : "receive_delivery_lines";
  const known = Object.values(receipt.handoffs || {}).filter((handoff) => handoff.operation === operation);
  const payableLines = ledger ? [...new Map(receipt.lines.map((line) => [line.line_id, line])).values()] : [];

  async function send(event) {
    event.preventDefault();
    if (!target?.uri || busy) return;
    const ref = { ...target, revision: target.revision.trim() };
    const args = { shipment, receipt: receipt.id };
    if (ledger) {
      args.movement = ref;
      if (document?.uri) args.document = { ...document, revision: document.revision.trim() };
      args.payments = Object.fromEntries(Object.entries(payments).map(([line, amount]) => [line, Math.round(Number(amount) * scale)]));
    } else {
      args.place = ref;
    }
    setBusy(true);
    setState("");
    try {
      const response = await fetch(ledger ? "/api/shipment-delivery-ledger" : "/api/shipment-delivery-inventory", {
        method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(args),
      });
      const result = await response.json();
      if (result.status === "done") {
        await onSaved();
        return;
      }
      const errors = { missing_destination_revision: "missing", missing_purchase_project: "project",
        missing_document_revision: "documentRevision", missing_received_quantities: "noReceived" };
      const refused = result.status === "failed" && !result.retryable && (t[result.code] ? result.code : "refused");
      setState(result.status === "pending" ? "pending" : errors[result.detail] || refused || "failed");
    } catch {
      setState("failed");
    } finally {
      setBusy(false);
      window.dispatchEvent(new CustomEvent("shipment-transfer-attempt", { detail: shipment }));
    }
  }

  return <>
    {known.map((handoff) => <Outcome key={handoff.request_id} handoff={handoff} receipt={receipt}
      ledger={ledger} currency={currency} lang={lang} scale={scale} t={t} />)}
    <details>
    <summary className="font-semibold">{ledger ? t.ledger : t.inventory}</summary>
    <form className="flex flex-wrap items-end gap-2 py-2" onSubmit={send}>
      <FamilyDestination shipment={shipment} kind={ledger ? "ledger" : "inventory"} lang={lang}
        value={target} onChange={setTarget} disabled={busy} />
      {ledger && <FamilyDestination shipment={shipment} kind="document" lang={lang}
        value={document} onChange={setDocument} disabled={busy} />}
      {payableLines.map((line) => <label key={line.line_id} className="grid min-w-0 gap-1">
        <span>{t.paid} · {line.title || line.line_id} ({currency})</span>
        <input type="number" step={1 / scale} min="0" value={payments[line.line_id] ?? ""}
          onChange={(event) => setPayments({ ...payments, [line.line_id]: event.target.value })} />
      </label>)}
      <Busy type="submit" className="btn btn-sm" busy={busy}
        disabled={!target?.uri || (ledger && !Object.values(payments).some((amount) => Number(amount) > 0))}>
        {state === "pending" ? t.check : ledger ? t.ledger : t.inventory}
      </Busy>
    </form>
    {state && <p className="help" role={state === "pending" ? "status" : "alert"}>{t[state]}</p>}
    </details>
  </>;
}

export function ReceiptLedgerHandoff(props) {
  return <Action {...props} ledger />;
}

export default function ReceiptHandoff(props) {
  return <div className="mt-1 flex flex-col gap-1">
    <Action {...props} ledger={false} />
    <ReceiptLedgerHandoff {...props} />
  </div>;
}
