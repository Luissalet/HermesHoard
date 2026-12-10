import React, { useState } from "react";
import { FamilyLinks, familyRefAddress } from "../../../../shared/Family.jsx";
import { useApp } from "../context.js";
import FamilyDestination from "./FamilyDestination.jsx";
import { Busy } from "./ui.jsx";

const copy = {
  es: { add: "Añadir aviso a Agenda", update: "Actualizar Agenda", linked: "Hito en Agenda",
    changed: "Actualizado desde Agenda", pending: "Agenda está procesando el aviso.",
    missing: "Elige un proyecto para añadir el aviso a Agenda.", failed: "No se ha podido actualizar Agenda. Reinténtalo." },
  en: { add: "Add reminder to Agenda", update: "Update Agenda", linked: "Agenda milestone",
    changed: "Updated from Agenda", pending: "Agenda is processing the reminder.",
    missing: "Choose a project to add the reminder to Agenda.", failed: "Could not update Agenda. Try again." },
};

export default function DepartureAgenda({ segment, plan, onChanged }) {
  const { lang } = useApp();
  const t = copy[lang] || copy.es;
  const [project, setProject] = useState(null);
  const [needsProject, setNeedsProject] = useState(false);
  const [message, setMessage] = useState("");
  const [busy, setBusy] = useState(false);
  const linked = plan.agenda_receipt?.result;

  async function send(event) {
    event.preventDefault();
    setBusy(true);
    setMessage("");
    try {
      const response = await fetch("/api/segment-departure-agenda", {
        method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ segment, ...(project && { project }) }),
      });
      const result = await response.json();
      if (result.code === "missing_project") {
        setNeedsProject(true);
        setMessage("missing");
      } else if (response.ok && result.status === "done") {
        setNeedsProject(false);
        await onChanged();
      } else {
        setMessage(result.status === "pending" ? "pending" : "failed");
      }
    } catch {
      setMessage("failed");
    } finally {
      setBusy(false);
    }
  }

  return <form className="mt-2 space-y-2" onSubmit={send}>
    {needsProject && <FamilyDestination kind="project" endpoint="/api/segment-departure-projects"
      lang={lang} value={project} onChange={setProject} disabled={busy} />}
    <Busy type="submit" className="btn btn-sm" busy={busy} disabled={needsProject && !project}>
      {linked ? t.update : t.add}
    </Busy>
    {linked && <p className="help">{t.linked} · <FamilyLinks className="break-all" lang={lang}>{familyRefAddress(linked)}</FamilyLinks></p>}
    {plan.changed_from_agenda && <p className="help">{t.changed}</p>}
    {message && <p className="help" role={message === "failed" ? "alert" : "status"}>{t[message]}</p>}
  </form>;
}
