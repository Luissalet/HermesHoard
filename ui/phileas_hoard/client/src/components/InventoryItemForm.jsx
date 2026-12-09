import React, { useState } from "react";
import { FamilyLinks } from "../../../../shared/Family.jsx";
import FamilyDestination from "./FamilyDestination.jsx";
import { Busy } from "./ui.jsx";

const copy = {
  es: { link: "Vincular artículo", change: "Cambiar artículo", saved: "Artículo vinculado", save: "Guardar vínculo",
    revision: "Indica la revisión del artículo.", error: "No se ha podido guardar el vínculo. Reinténtalo." },
  en: { link: "Link item", change: "Change item", saved: "Linked item", save: "Save link",
    revision: "Enter the item revision.", error: "Could not save the link. Try again." },
};

export default function InventoryItemForm({ shipment, line, lang, reload }) {
  const t = copy[lang] || copy.es;
  const [chosen, setChosen] = useState(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  async function save(event) {
    event.preventDefault();
    if (!chosen?.uri || busy) return;
    setBusy(true);
    setError("");
    try {
      const response = await fetch("/api/shipment-purchase-item", {
        method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ shipment, line_id: line.line_id, item: chosen }),
      });
      if (!response.ok) {
        const body = await response.json();
        setError(body.detail === "missing_item_revision" ? t.revision : t.error);
        return;
      }
      await reload();
    } catch {
      setError(t.error);
    } finally {
      setBusy(false);
    }
  }

  return <div className="space-y-1">
    {line.inventory_item && <p className="help">{t.saved}{" · "}
      <FamilyLinks className="break-all" lang={lang}>{line.inventory_item.uri}</FamilyLinks>
    </p>}
    <details>
      <summary className="font-semibold">{line.inventory_item ? t.change : t.link}</summary>
      <form className="flex flex-wrap items-end gap-2 py-2" onSubmit={save}>
        <FamilyDestination shipment={shipment} kind="inventory_item" lang={lang}
          value={chosen} onChange={setChosen} disabled={busy} />
        <Busy type="submit" className="btn btn-sm" busy={busy} disabled={!chosen?.uri}>{t.save}</Busy>
      </form>
      {error && <p className="help" role="alert">{error}</p>}
    </details>
  </div>;
}
