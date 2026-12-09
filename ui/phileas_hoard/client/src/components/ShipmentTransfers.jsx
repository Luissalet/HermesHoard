import React, { useEffect, useState } from "react";
import { FamilyLinks } from "../../../../shared/Family.jsx";
import { Busy, Section } from "./ui.jsx";

const copy = {
  es: { title: "Envíos a la familia", receive_delivery_lines: "Entrega a inventario", reconcile_purchase: "Conciliación",
    agenda_put_milestone: "Recogida en Agenda", pending: "El destino sigue procesando el envío",
    unconfirmed: "A la espera de respuesta", failed: "El destino no ha confirmado el envío", done: "Confirmado",
    resume: "Reanudar", loadError: "No se han podido consultar los envíos a la familia.", retry: "Reintentar" },
  en: { title: "Family transfers", receive_delivery_lines: "Inventory delivery", reconcile_purchase: "Reconciliation",
    agenda_put_milestone: "Agenda pickup", pending: "The destination is still processing the transfer",
    unconfirmed: "Awaiting a reply", failed: "The destination has not confirmed the transfer", done: "Confirmed",
    resume: "Resume", loadError: "Could not load family transfers.", retry: "Try again" },
};

export default function ShipmentTransfers({ shipment, lang }) {
  const t = copy[lang] || copy.es;
  const [items, setItems] = useState([]);
  const [completed, setCompleted] = useState([]);
  const [error, setError] = useState(false);
  const [busy, setBusy] = useState("");

  async function load(signal) {
    try {
      const response = await fetch("/api/shipment-transfers?" + new URLSearchParams({ shipment }), { signal });
      if (!response.ok) throw new Error();
      const { items } = await response.json();
      if (!signal?.aborted) {
        setItems(items);
        setError(false);
      }
    } catch {
      if (!signal?.aborted) setError(true);
    }
  }

  useEffect(() => {
    const controller = new AbortController();
    const refresh = (event) => {
      if (!event || event.detail === shipment) void load(controller.signal);
    };
    refresh();
    window.addEventListener("shipment-transfer-attempt", refresh);
    return () => {
      controller.abort();
      window.removeEventListener("shipment-transfer-attempt", refresh);
    };
  }, [shipment]);

  async function resume(entry) {
    const { request_id } = entry;
    setBusy(request_id);
    try {
      const response = await fetch("/api/shipment-transfers", {
        method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ shipment, request_id }),
      });
      if (!response.ok) throw new Error();
      const result = await response.json();
      if (result.status === "done") {
        setItems((previous) => previous.filter((item) => item.request_id !== request_id));
        setCompleted((previous) => [{ ...entry, ...result }, ...previous]);
        window.dispatchEvent(new CustomEvent("shipment-transfer-complete", { detail: shipment }));
      }
      await load();
      if (result.status === "failed") {
        setItems((previous) => previous.map((item) => item.request_id === request_id ? { ...item, status: "failed" } : item));
      }
    } catch {
      setItems((previous) => previous.map((item) => item.request_id === request_id ? { ...item, status: "failed" } : item));
    } finally {
      setBusy("");
    }
  }

  if (!items.length && !completed.length && !error) return null;
  return <Section id="shipment-transfers" title={t.title}>
    <div className="panel space-y-3">
      {error && <p className="help" role="alert">{t.loadError}{" "}
        <button type="button" className="btn btn-sm" onClick={() => load()}>{t.retry}</button>
      </p>}
      {[...items, ...completed].map((entry) => <div key={entry.request_id} className="space-y-1">
        <strong>{t[entry.operation]}</strong>
        <p className="help" role="status">{t[entry.status]}</p>
        {(entry.result || entry.destination) && <FamilyLinks className="help break-all" lang={lang}>
          {entry.result?.uri || entry.destination}
        </FamilyLinks>}
        {entry.status !== "done" && <div>
          <Busy className="btn btn-sm" busy={busy === entry.request_id} disabled={!!busy}
            onClick={() => resume(entry)}>{t.resume}</Busy>
        </div>}
      </div>)}
    </div>
  </Section>;
}
