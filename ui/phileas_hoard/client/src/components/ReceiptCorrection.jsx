import React, { useRef, useState } from "react";
import { Busy } from "./ui.jsx";
import { requestId } from "./PurchaseLineForm.jsx";
import { clock, locale } from "../format.js";

const copy = {
  es: { title: "Corregir cantidades", save: "Guardar corrección", applied: "Ajustado en Hermes",
    error: "No se ha podido guardar la corrección. Reinténtalo.", previous: "Antes" },
  en: { title: "Correct quantities", save: "Save correction", applied: "Adjusted in Hermes",
    error: "Could not save the correction. Try again.", previous: "Before" },
};

function group(lines) {
  const grouped = new Map();
  for (const line of lines) {
    const quantity = (grouped.get(line.line_id)?.quantity || 0) + line.quantity;
    grouped.set(line.line_id, { ...line, quantity: Number(quantity.toPrecision(14)) });
  }
  return [...grouped.values()];
}

export default function ReceiptCorrection({ shipment, receipt, lang, reload }) {
  const t = copy[lang] || copy.es;
  const lines = group(receipt.lines);
  const [values, setValues] = useState({});
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(false);
  const attempt = useRef(null);
  const format = new Intl.NumberFormat(locale(lang), { maximumFractionDigits: 12 });
  const edits = lines.filter((line) => values[line.line_id] != null && values[line.line_id] !== ""
    && Number(values[line.line_id]) !== line.quantity)
    .map((line) => ({ line_id: line.line_id, quantity: Number(values[line.line_id]) }));

  async function save(event) {
    event.preventDefault();
    if (busy || !edits.length) return;
    const draft = JSON.stringify(edits);
    if (attempt.current?.draft !== draft) attempt.current = { draft, id: requestId("correction") };
    setBusy(true);
    setError(false);
    try {
      const response = await fetch("/api/shipment-purchase-receipts/correction", {
        method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ shipment, receipt: receipt.id, request_id: attempt.current.id, lines: edits }),
      });
      if (!response.ok || (await response.json()).status !== "done") throw new Error();
      await reload();
      setValues({});
      attempt.current = null;
    } catch {
      setError(true);
    } finally {
      setBusy(false);
    }
  }

  return <>
    {receipt.corrections?.length > 0 && <p className="help">{t.applied}</p>}
    <details className="mt-1">
      <summary className="font-semibold">{t.title}</summary>
      <form className="flex flex-wrap items-end gap-2 py-2" onSubmit={save}>
        {lines.map((line) => <label key={line.line_id} className="grid gap-1">
          <span>{line.title || line.line_id} ({line.unit})</span>
          <input type="number" step="any" min="0" value={values[line.line_id] ?? line.quantity}
            onChange={(event) => setValues({ ...values, [line.line_id]: event.target.value })} />
        </label>)}
        <Busy type="submit" className="btn btn-sm" busy={busy} disabled={!edits.length}>{t.save}</Busy>
      </form>
      {error && <p className="help" role="alert">{t.error}</p>}
      {receipt.corrections?.length > 0 && <ul className="m-0 list-none p-0">
        {receipt.corrections.map((change) => <li key={change.request_id}>
          <time dateTime={change.at}>{clock(Date.parse(change.at) / 1000, lang)}</time>{" · "}{t.previous}{" "}
          {change.previous.map((line) => (line.title || line.line_id) + " · " + format.format(line.quantity) + " " + line.unit).join(", ")}
        </li>)}
      </ul>}
    </details>
  </>;
}
