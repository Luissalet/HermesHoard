import React, { useEffect, useState } from "react";
import { FamilyLinks } from "./FamilyRelated.jsx";

const labels = {
  es: { title: "Gasto de la compra", amount: "Importe en la moneda de la cuenta", account: "Cuenta",
    category: "Categoría", save: "Guardar gasto", saving: "Guardando…", loading: "Consultando…",
    saved: "Gasto guardado", error: "No se ha podido guardar el gasto. Revisa la cuenta, la categoría y el importe." },
  en: { title: "Purchase expense", amount: "Amount in the account currency", account: "Account",
    category: "Category", save: "Save expense", saving: "Saving…", loading: "Looking up…",
    saved: "Expense saved", error: "The expense could not be saved. Check the account, category and amount." },
};

export default function ShipmentExpense({ shipment, lang }) {
  const copy = labels[lang] || labels.es;
  const [uri, setUri] = useState(null);
  const [busy, setBusy] = useState(false);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(false);

  useEffect(() => {
    const controller = new AbortController();
    fetch("/api/shipments/" + encodeURIComponent(shipment) + "/expense", { signal: controller.signal })
      .then(async (response) => {
        if (response.ok) setUri((await response.json()).uri);
      })
      .catch(() => {})
      .finally(() => { if (!controller.signal.aborted) setLoading(false); });
    return () => controller.abort();
  }, [shipment]);

  async function save(event) {
    event.preventDefault();
    const fields = Object.fromEntries(new FormData(event.currentTarget));
    setBusy(true);
    setError(false);
    try {
      const response = await fetch("/api/shipment-expenses", {
        method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ shipment, ...fields }),
      });
      if (!response.ok) throw new Error();
      setUri((await response.json()).uri);
    } catch {
      setError(true);
    } finally {
      setBusy(false);
    }
  }

  return <details className="panel space-y-3">
    <summary className="font-semibold cursor-pointer">{copy.title}</summary>
    {loading ? <p role="status">{copy.loading}</p>
      : uri ? <div className="space-y-1">
        <p role="status">{copy.saved}</p>
        <FamilyLinks className="break-all" lang={lang}>{uri}</FamilyLinks>
      </div>
      : <form className="flex flex-wrap items-end gap-3" onSubmit={save}>
        <label className="grid gap-1">{copy.amount}<input className="field" name="amount" inputMode="decimal" required /></label>
        <label className="grid gap-1">{copy.account}<input className="field" name="account" /></label>
        <label className="grid gap-1">{copy.category}<input className="field" name="category" /></label>
        <button className="btn btn-primary" type="submit" disabled={busy}>{busy ? copy.saving : copy.save}</button>
        {error && <p className="w-full" role="alert">{copy.error}</p>}
      </form>}
  </details>;
}
