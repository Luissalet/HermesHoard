import React, { useState } from "react";
import { clock } from "../format.js";
import { FamilyLinks, familyRefAddress } from "../../../../shared/Family.jsx";
import { Busy } from "./ui.jsx";

const copy = {
  es: { title: "Cambiar cantidad pedida", amount: "Cantidad pedida", save: "Guardar cantidad",
    failed: "No se ha podido guardar la cantidad. Reinténtalo.", changes: "Cambios en lo pedido", here: "Editado aquí", source: "Del pedido de origen" },
  en: { title: "Change ordered quantity", amount: "Ordered quantity", save: "Save quantity",
    failed: "Could not save the quantity. Try again.", changes: "Changes to ordered quantity", here: "Edited here", source: "From the original order" },
};

export default function PurchaseLineQuantity({ shipment, line, lang, number, reload }) {
  const t = copy[lang] || copy.es;
  const [draft, setDraft] = useState(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(false);
  const value = draft ?? line.quantity;

  async function save(event) {
    event.preventDefault();
    setBusy(true);
    setError(false);
    try {
      const response = await fetch("/api/shipment-purchase-quantity", {
        method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ shipment, line_id: line.line_id, quantity: Number(value) }),
      });
      if (!response.ok) throw new Error();
      await reload();
      setDraft(null);
    } catch {
      setError(true);
    } finally {
      setBusy(false);
    }
  }

  return <>
    <details>
      <summary className="font-medium">{t.title}</summary>
      <form className="flex flex-wrap items-end gap-2 py-2" onSubmit={save}>
        <label className="grid min-w-0 gap-1">
          <span>{t.amount} · {line.unit}</span>
          <input type="number" step="any" min="0" value={value}
            onChange={(event) => setDraft(event.target.value)} disabled={busy} required />
        </label>
        <Busy type="submit" className="btn btn-sm min-h-11" busy={busy} disabled={value === "" || Number(value) === line.quantity}>
          {t.save}
        </Busy>
      </form>
      {error && <p className="help" role="alert">{t.failed}</p>}
    </details>
    {line.activity.changes.length > 0 && <div>
      <p className="font-medium">{t.changes}</p>
      <ul className="m-0 list-none space-y-1 p-0">
        {[...line.activity.changes].reverse().map((change, index) => <li key={change.at + ":" + index} className="flex flex-wrap gap-x-2">
          <time className="help" dateTime={change.at}>{clock(Date.parse(change.at) / 1000, lang)}</time>
          <span>{number.format(change.before)} → {number.format(change.after)} {change.unit}</span>
          {change.source
            ? <span className="help min-w-0 break-all">{t.source} · <FamilyLinks lang={lang}>{familyRefAddress(change.source)}</FamilyLinks></span>
            : <span className="help">{t.here}</span>}
        </li>)}
      </ul>
    </div>}
  </>;
}
