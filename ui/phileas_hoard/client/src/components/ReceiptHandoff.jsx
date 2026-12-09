import React, { useState } from "react";
import { FamilyLinks } from "../../../../shared/Family.jsx";
import { Busy } from "./ui.jsx";
import FamilyDestination from "./FamilyDestination.jsx";

const copy = {
  es: { inventory: "Enviar a inventario", ledger: "Conciliar movimiento", paid: "Pagado",
    pending: "El destino sigue procesando el envío.", check: "Consultar de nuevo", saved: "Envío confirmado",
    missing: "Indica la revisión de la ficha de destino.", project: "Asocia un proyecto al pedido para enviar la recepción.",
    document: "Justificante", documentRevision: "Indica la revisión del justificante.",
    failed: "No se ha podido completar el envío. Reinténtalo." },
  en: { inventory: "Send to inventory", ledger: "Reconcile movement", paid: "Paid",
    pending: "The destination is still processing the delivery.", check: "Check again", saved: "Delivery confirmed",
    missing: "Enter the revision of the destination record.", project: "Link a project to the order to send the receipt.",
    document: "Supporting document", documentRevision: "Enter the supporting document revision.",
    failed: "Could not complete the delivery. Try again." },
};

function Action({ shipment, receipt, currency, lang, ledger, onSaved }) {
  const t = copy[lang] || copy.es;
  const [target, setTarget] = useState(null);
  const [document, setDocument] = useState(null);
  const [payments, setPayments] = useState({});
  const [state, setState] = useState("");
  const [busy, setBusy] = useState(false);
  const digits = new Intl.NumberFormat(lang, { style: "currency", currency }).resolvedOptions().maximumFractionDigits;
  const scale = 10 ** digits;
  const operation = ledger ? "reconcile_purchase" : "receive_delivery_lines";
  const known = Object.values(receipt.handoffs || {}).filter((handoff) => handoff.operation === operation);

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
        missing_document_revision: "documentRevision" };
      setState(result.status === "pending" ? "pending" : errors[result.detail] || "failed");
    } catch {
      setState("failed");
    } finally {
      setBusy(false);
      window.dispatchEvent(new CustomEvent("shipment-transfer-attempt", { detail: shipment }));
    }
  }

  return <details>
    <summary className="font-semibold">{ledger ? t.ledger : t.inventory}</summary>
    {known.map((handoff) => <div key={handoff.request_id} className="help">
      <p>{t.saved} · <FamilyLinks className="break-all" lang={lang}>{handoff.result.uri}</FamilyLinks></p>
      {handoff.document && <p>{t.document} · <FamilyLinks className="break-all" lang={lang}>{handoff.document.uri}</FamilyLinks></p>}
    </div>)}
    <form className="flex flex-wrap items-end gap-2 py-2" onSubmit={send}>
      <FamilyDestination shipment={shipment} kind={ledger ? "ledger" : "inventory"} lang={lang}
        value={target} onChange={setTarget} disabled={busy} />
      {ledger && <FamilyDestination shipment={shipment} kind="document" lang={lang}
        value={document} onChange={setDocument} disabled={busy} />}
      {ledger && receipt.lines.map((line) => <label key={line.line_id} className="grid min-w-0 gap-1">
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
  </details>;
}

export default function ReceiptHandoff(props) {
  return <div className="mt-1 flex flex-col gap-1">
    <Action {...props} ledger={false} />
    <Action {...props} ledger />
  </div>;
}
