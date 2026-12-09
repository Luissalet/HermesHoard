import React, { useEffect, useState } from "react";
import { FamilyLinks } from "../../../../shared/Family.jsx";
import { Busy } from "./ui.jsx";

const copy = {
  es: { add: "Añadir a Agenda", update: "Actualizar Agenda", project: "Dirección del proyecto de Atlas",
    revision: "Revisión, si no consta en la memoria", linked: "Hito en Agenda", changed: "Actualizado desde Agenda",
    planned: "Previsto", done: "Completado", cancelled: "Cancelado", pending: "Agenda está procesando el hito.",
    missing: "Indica una referencia de proyecto con su revisión.", failed: "No se ha podido actualizar Agenda. Reinténtalo." },
  en: { add: "Add to Agenda", update: "Update Agenda", project: "Atlas project address",
    revision: "Revision, if unavailable in memory", linked: "Agenda milestone", changed: "Updated from Agenda",
    planned: "Planned", done: "Complete", cancelled: "Cancelled", pending: "Agenda is processing the milestone.",
    missing: "Enter a project reference with its revision.", failed: "Could not update Agenda. Try again." },
};

async function load(shipment) {
  const response = await fetch("/api/shipment-agenda?" + new URLSearchParams({ shipment }));
  if (!response.ok) throw new Error();
  return response.json();
}

export default function PickupAgenda({ shipment, lang }) {
  const t = copy[lang] || copy.es;
  const [agenda, setAgenda] = useState(null);
  const [uri, setUri] = useState("");
  const [revision, setRevision] = useState("");
  const [message, setMessage] = useState("");
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    let active = true;
    const refresh = (event) => {
      if (!event || event.detail === shipment) {
        load(shipment).then((value) => {
          if (active) { setAgenda(value); setMessage(""); }
        }).catch(() => {
          if (active) setMessage("failed");
        });
      }
    };
    refresh();
    window.addEventListener("shipment-transfer-complete", refresh);
    return () => {
      active = false;
      window.removeEventListener("shipment-transfer-complete", refresh);
    };
  }, [shipment]);

  async function send(event) {
    event.preventDefault();
    setBusy(true);
    setMessage("");
    try {
      const body = { shipment };
      if (uri.trim()) body.project = { uri: uri.trim(), revision: revision.trim() };
      const response = await fetch("/api/shipment-agenda", {
        method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body),
      });
      const result = await response.json();
      if (!response.ok || result.status === "failed") {
        setMessage(result.code === "missing_project" ? "missing" : "failed");
      } else if (result.status === "done") {
        setAgenda(await load(shipment));
      } else {
        setMessage("pending");
      }
    } catch {
      setMessage("failed");
    } finally {
      setBusy(false);
      window.dispatchEvent(new CustomEvent("shipment-transfer-attempt", { detail: shipment }));
    }
  }

  return <div id="pickup-agenda">
    {agenda && <form className="flex flex-wrap items-end gap-2" onSubmit={send}>
      {!agenda.has_project && <>
        <label className="grid min-w-0 gap-1">
          <span>{t.project}</span>
          <input value={uri} onChange={(event) => setUri(event.target.value)} />
        </label>
        <label className="grid min-w-0 gap-1">
          <span>{t.revision}</span>
          <input value={revision} onChange={(event) => setRevision(event.target.value)} />
        </label>
      </>}
      <Busy type="submit" className="btn btn-sm" busy={busy} disabled={!agenda.has_project && !uri.trim()}>
        {agenda.result ? t.update : t.add}
      </Busy>
    </form>}
    {agenda?.result && <p className="help">{t.linked}{" · "}
      <FamilyLinks className="break-all" lang={lang}>{agenda.result.uri}</FamilyLinks>
    </p>}
    {agenda?.change && <p className="help">{t.changed}{" · "}{t[agenda.change.state]}</p>}
    {message && <p className="help" role={message === "pending" ? "status" : "alert"}>{t[message]}</p>}
  </div>;
}
