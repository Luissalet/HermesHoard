import React, { useRef, useState } from "react";
import PackagePicker from "./PackagePicker.jsx";
import { Busy } from "./ui.jsx";
import { locale } from "../format.js";

const copy = {
  es: { title: "Paquetes previstos", choose: "Planificar un paquete", edit: "Editar cantidades", quantity: "Cantidad prevista",
    save: "Guardar previsión", saved: "Previsión guardada.", error: "No se ha podido guardar la previsión.", package: "Paquete" },
  en: { title: "Expected packages", choose: "Plan a package", edit: "Edit quantities", quantity: "Expected quantity",
    save: "Save plan", saved: "Plan saved.", error: "Could not save the plan.", package: "Package" },
};

export default function PurchasePackagePlans({ shipment, order, lang, reload }) {
  const t = copy[lang] || copy.es;
  const plans = order.package_plans || [];
  const [selected, setSelected] = useState(null);
  const [draft, setDraft] = useState({});
  const [message, setMessage] = useState("");
  const [busy, setBusy] = useState(false);
  const editor = useRef(null);
  const quantity = new Intl.NumberFormat(locale(lang), { maximumFractionDigits: 12 });

  function selectPackage(packageInfo) {
    const plan = plans.find((entry) => entry.package.shipment === packageInfo.shipment);
    setSelected(packageInfo);
    setDraft(Object.fromEntries((plan?.lines || []).map((line) => [line.line_id, line.quantity])));
    setMessage("");
    editor.current.open = true;
  }

  async function save(event) {
    event.preventDefault();
    if (!selected || busy) return;
    const lines = Object.entries(draft).map(([line_id, value]) => ({ line_id, quantity: Number(value) }))
      .filter((line) => line.quantity > 0);
    setBusy(true);
    setMessage("");
    try {
      const response = await fetch("/api/shipment-package-plans", { method: "POST",
        headers: { "Content-Type": "application/json" }, body: JSON.stringify({ shipment, package: selected.shipment, lines }) });
      if (!response.ok) throw new Error();
      await reload();
      setMessage(t.saved);
    } catch {
      setMessage(t.error);
    } finally {
      setBusy(false);
    }
  }

  return <section aria-labelledby="purchase-package-plans">
    <h3 id="purchase-package-plans">{t.title}</h3>
    {plans.length > 0 && <ul className="m-0 list-none space-y-2 p-0">
      {plans.map((plan) => <li key={plan.package.shipment}>
        <a className="btn-link break-words" href={plan.package.url}>{plan.package.title || t.package}</a>
        <p className="help">{plan.lines.map((line) => line.title + " · " + quantity.format(line.quantity) + " " + line.unit).join(", ")}</p>
        <button type="button" className="btn btn-sm min-h-11" disabled={busy} onClick={() => selectPackage(plan.package)}
          aria-label={t.edit + " · " + (plan.package.title || t.package)}>{t.edit}</button>
      </li>)}
    </ul>}
    <details ref={editor}>
      <summary className="font-semibold">{t.choose}</summary>
      <PackagePicker lang={lang} disabled={busy} onPick={selectPackage} />
      {selected && <form className="space-y-2 py-2" onSubmit={save}>
        <p><strong>{selected.title || t.package}</strong></p>
        {order.lines.map((line) => <label key={line.line_id} className="flex flex-wrap items-center gap-2">
          <span>{t.quantity} · {line.title || line.line_id} ({line.unit})</span>
          <input type="number" step="any" min="0" value={draft[line.line_id] ?? ""} disabled={busy}
            onChange={(event) => setDraft({ ...draft, [line.line_id]: event.target.value })} />
        </label>)}
        <Busy className="btn btn-sm min-h-11" type="submit" busy={busy}>{t.save}</Busy>
      </form>}
      {message && <p className="help" role="status">{message}</p>}
    </details>
  </section>;
}
