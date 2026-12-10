import React, { useState } from "react";
import FamilyDestination from "./FamilyDestination.jsx";
import { Busy } from "./ui.jsx";

const copy = {
  es: { title: "Enviar recepciones a inventario", send: "Enviar a esta ubicación",
    counts: ({ done, pending, failed, skipped }) => done + (done === 1 ? " confirmada · " : " confirmadas · ") + pending + " en curso · " + failed + " con error · " + skipped + " en otra ubicación",
    project: "Asocia un proyecto al pedido para enviar sus recepciones.", revision: "Indica la revisión de la ubicación.",
    error: "No se han podido enviar las recepciones. Reinténtalo." },
  en: { title: "Send receipts to inventory", send: "Send to this location",
    counts: ({ done, pending, failed, skipped }) => done + " confirmed · " + pending + " in progress · " + failed + " failed · " + skipped + " at another location",
    project: "Link a project to the order to send its receipts.", revision: "Enter the revision of the location.",
    error: "Could not send the receipts. Try again." },
};

export default function ReceiptInventoryBatch({ shipment, packageId, orderLabel, lang, reload }) {
  const t = copy[lang] || copy.es;
  const [place, setPlace] = useState(null);
  const [busy, setBusy] = useState(false);
  const [summary, setSummary] = useState("");
  const [error, setError] = useState("");

  async function send(event) {
    event.preventDefault();
    if (!place?.uri || busy) return;
    setBusy(true);
    setSummary("");
    setError("");
    try {
      const response = await fetch("/api/shipment-delivery-inventory/batch", {
        method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ shipment, package: packageId, place: { ...place, revision: place.revision.trim() } }),
      });
      const result = await response.json();
      if (!response.ok) {
        setError(result.detail === "missing_purchase_project" ? t.project : t.error);
        return;
      }
      setSummary(t.counts(result.counts));
      if (result.items.some((item) => item.code === "missing_destination_revision")) setError(t.revision);
      if (result.counts.done) await reload();
    } catch {
      setError(t.error);
    } finally {
      setBusy(false);
      window.dispatchEvent(new CustomEvent("shipment-transfer-attempt", { detail: shipment }));
    }
  }

  return <details className="my-2">
    <summary className="font-semibold">{t.title}{orderLabel ? " · " + orderLabel : ""}</summary>
    <form className="space-y-2 py-2" onSubmit={send}>
      <FamilyDestination shipment={shipment} kind="inventory" value={place} onChange={setPlace} lang={lang} disabled={busy} />
      <Busy type="submit" className="btn btn-sm min-h-11" busy={busy} disabled={!place?.uri}>{t.send}</Busy>
    </form>
    {summary && <p className="help" role="status">{summary}</p>}
    {error && <p className="help" role="alert">{error}</p>}
  </details>;
}
