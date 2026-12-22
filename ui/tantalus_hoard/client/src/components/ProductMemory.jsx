import React, { useState } from "react";
import { familyUri } from "./FamilyRelated.jsx";

const labels = {
  es: { title: "Memoria central", read: "Consultar", save: "Guardar", loading: "Consultando…", saving: "Guardando…",
    saved: "Guardado en la memoria central.", queued: "Pendiente de enviar a la memoria central.",
    empty: "Este elemento aún no aparece en la memoria central.", error: "La memoria central no ha podido contestar.",
    cached: "Última consulta" },
  en: { title: "Central memory", read: "Look up", save: "Save", loading: "Looking up…", saving: "Saving…",
    saved: "Saved in central memory.", queued: "Waiting to send to central memory.",
    empty: "This item is not in central memory yet.", error: "Central memory could not answer.",
    cached: "Last lookup" },
};

export default function ProductMemory({ kind, id, lang }) {
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState("");
  const copy = labels[lang] || labels.es;
  const source = familyUri(kind, id);
  async function run(save) {
    setBusy(true);
    setMessage(save ? copy.saving : copy.loading);
    const endpoint = "/api/products/memory";
    try {
      const response = save
        ? await fetch(endpoint, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ source }) })
        : await fetch(endpoint + "?" + new URLSearchParams({ source }));
      if (!response.ok) throw new Error();
      const data = await response.json();
      setMessage(save ? (data.queued ? copy.queued : copy.saved)
        : data.item ? (data.cached ? copy.cached + " · " : "") + data.item.title : copy.empty);
    } catch {
      setMessage(copy.error);
    } finally {
      setBusy(false);
    }
  }

  return <details className="min-w-0">
    <summary className="btn btn-sm cursor-pointer">{copy.title}</summary>
    <div className="mt-2 flex flex-wrap gap-2">
      <button type="button" className="btn btn-sm" disabled={busy} onClick={() => run(false)}>{copy.read}</button>
      <button type="button" className="btn btn-sm" disabled={busy} onClick={() => run(true)}>{copy.save}</button>
    </div>
    <div className="help mt-1 break-words" role="status">{message}</div>
  </details>;
}
