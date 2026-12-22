import React, { useEffect, useState } from "react";
import { FamilyLinks } from "../../../../shared/Family.jsx";
import { Busy } from "./ui.jsx";
import FamilyDestination from "./FamilyDestination.jsx";

const copy = {
  es: { add: "Añadir a Agenda", update: "Actualizar Agenda", linked: "Hito en Agenda", changed: "Actualizado desde Agenda",
    planned: "Previsto", done: "Completado", cancelled: "Cancelado", pending: "Agenda está procesando el hito.",
    missing: "Indica una referencia de proyecto con su revisión.", failed: "No se ha podido actualizar Agenda. Reinténtalo." },
  en: { add: "Add to Agenda", update: "Update Agenda", linked: "Agenda milestone", changed: "Updated from Agenda",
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
  const [project, setProject] = useState(null);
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
    window.addEventListener("shipment-purchase-project-set", refresh);
    return () => {
      active = false;
      window.removeEventListener("shipment-transfer-complete", refresh);
      window.removeEventListener("shipment-purchase-project-set", refresh);
    };
  }, [shipment]);

  async function send(event) {
    event.preventDefault();
    setBusy(true);
    setMessage("");
    try {
      const body = { shipment };
      if (project?.uri) body.project = { ...project, revision: project.revision.trim() };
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
      {!agenda.has_project && <FamilyDestination shipment={shipment} kind="project" lang={lang}
        value={project} onChange={setProject} disabled={busy} />}
      <Busy type="submit" className="btn btn-sm" busy={busy} disabled={!agenda.has_project && !project?.uri}>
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
