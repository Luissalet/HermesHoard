import React, { useState } from "react";
import { money } from "../format.js";
import { Section } from "./ui.jsx";

const copy = {
  es: { title: "Presupuesto del viaje", limit: "Presupuesto del grupo", spent: "Gasto registrado",
    remaining: "Disponible", exceeded: "Por encima del presupuesto", save: "Guardar presupuesto", clear: "Quitar presupuesto",
    busy: "Guardando…", error: "No se ha podido guardar el presupuesto. Reinténtalo." },
  en: { title: "Trip budget", limit: "Group budget", spent: "Recorded spending",
    remaining: "Remaining", exceeded: "Over budget", save: "Save budget", clear: "Remove budget",
    busy: "Saving…", error: "Could not save the budget. Try again." },
};

export default function TripBudget({ tripId, budget, total, currency, lang, onSaved }) {
  const t = copy[lang] || copy.es;
  const [amount, setAmount] = useState(budget?.limit ?? "");
  const [busy, setBusy] = useState(false);
  const [failed, setFailed] = useState(false);

  async function save(value) {
    setBusy(true);
    setFailed(false);
    try {
      const response = await fetch("/api/trip-budget", {
        method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ trip: tripId, amount: value }),
      });
      if (!response.ok) throw new Error();
      const result = await response.json();
      setAmount(result.budget?.limit ?? "");
      await onSaved();
    } catch {
      setFailed(true);
    } finally {
      setBusy(false);
    }
  }

  return <Section id="sec-budget" title={t.title}>
    <div className="panel space-y-3">
      <dl className="flex flex-wrap gap-x-6 gap-y-2" role="status">
        <div><dt className="help">{t.spent}</dt><dd className="num m-0">{money(total, currency, lang)}</dd></div>
        {budget && <div>
          <dt className="help">{budget.remaining < 0 ? t.exceeded : t.remaining}</dt>
          <dd className="num m-0">{money(Math.abs(budget.remaining), currency, lang)}</dd>
        </div>}
      </dl>
      <form className="flex flex-wrap items-end gap-2" onSubmit={(event) => {
        event.preventDefault();
        void save(Number(amount));
      }}>
        <label className="grid gap-1">
          <span>{t.limit} ({currency})</span>
          <input className="field" type="number" step="any" value={amount} onChange={(event) => setAmount(event.target.value)} />
        </label>
        <button type="submit" className="btn btn-sm" disabled={busy || amount === ""}>{busy ? t.busy : t.save}</button>
        {budget && <button type="button" className="btn btn-sm" disabled={busy} onClick={() => save(null)}>{t.clear}</button>}
      </form>
      {failed && <p className="help" role="alert">{t.error}</p>}
    </div>
  </Section>;
}
