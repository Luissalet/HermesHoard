import React, { useRef, useState } from "react";
import { Busy } from "./ui.jsx";
import FamilyDestination from "./FamilyDestination.jsx";
import { FamilyLinks } from "../../../../shared/Family.jsx";

const copy = {
  es: { add: "Añadir línea", title: "Artículo", quantity: "Cantidad pedida", unit: "Unidad", currency: "Moneda",
    error: "No se ha podido añadir la línea. Reinténtalo.", project: "Proyecto del pedido",
    saveProject: "Guardar proyecto", projectError: "No se ha podido guardar el proyecto.",
    projectRevision: "Indica la revisión del proyecto." },
  en: { add: "Add line", title: "Item", quantity: "Ordered quantity", unit: "Unit", currency: "Currency",
    error: "Could not add the line. Try again.", project: "Order project",
    saveProject: "Save project", projectError: "Could not save the project.",
    projectRevision: "Enter the project revision." },
};

function requestId(prefix) {
  const random = crypto.getRandomValues(new Uint32Array(4));
  return prefix + "-" + Array.from(random, (part) => part.toString(16).padStart(8, "0")).join("");
}

export { requestId };

export function ProjectForm({ shipment, order, lang, reload }) {
  const t = copy[lang] || copy.es;
  const [project, setProject] = useState(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  async function save(event) {
    event.preventDefault();
    if (!project?.uri || busy) return;
    setBusy(true);
    setError("");
    try {
      const response = await fetch("/api/shipment-purchase-project", {
        method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ shipment, project }),
      });
      if (!response.ok) {
        const result = await response.json();
        setError(result.detail === "missing_project_revision" ? t.projectRevision : t.projectError);
        return;
      }
      await reload();
      window.dispatchEvent(new CustomEvent("shipment-purchase-project-set", { detail: shipment }));
    } catch {
      setError(t.projectError);
    } finally {
      setBusy(false);
    }
  }

  return <details>
    <summary className="font-semibold">{t.project}</summary>
    {order.project && <FamilyLinks className="help break-all" lang={lang}>{order.project.uri}</FamilyLinks>}
    <form className="flex flex-wrap items-end gap-2 py-2" onSubmit={save}>
      <FamilyDestination shipment={shipment} kind="project" lang={lang} value={project} onChange={setProject} disabled={busy} />
      <Busy type="submit" className="btn btn-sm" busy={busy} disabled={!project?.uri}>{t.saveProject}</Busy>
    </form>
    {error && <p className="help" role="alert">{error}</p>}
  </details>;
}

export default function PurchaseLineForm({ shipment, currency, hasOrder, lang, reload }) {
  const t = copy[lang] || copy.es;
  const [title, setTitle] = useState("");
  const [amount, setAmount] = useState("");
  const [unit, setUnit] = useState("");
  const [curr, setCurr] = useState(currency);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(false);
  const attempt = useRef(null);
  const ready = !!title.trim() && !!unit.trim() && Number(amount) > 0;

  async function add(event) {
    event.preventDefault();
    if (!ready || busy) return;
    const args = { shipment, title: title.trim(), quantity: Number(amount), unit: unit.trim(), currency: curr.trim() };
    const draft = JSON.stringify(args);
    if (attempt.current?.draft !== draft) attempt.current = { draft, id: requestId("line") };
    setBusy(true);
    setError(false);
    try {
      const response = await fetch("/api/shipment-purchase-line", {
        method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ ...args, request_id: attempt.current.id }),
      });
      if (!response.ok || (await response.json()).status !== "done") throw new Error();
      await reload();
      setTitle("");
      setAmount("");
      setUnit("");
      attempt.current = null;
    } catch {
      setError(true);
    } finally {
      setBusy(false);
    }
  }

  return <details>
    <summary className="font-semibold">{t.add}</summary>
    <form className="flex flex-wrap items-end gap-2 py-2" onSubmit={add}>
      <label className="grid gap-1"><span>{t.title}</span><input value={title} onChange={(event) => setTitle(event.target.value)} /></label>
      <label className="grid gap-1"><span>{t.quantity}</span><input type="number" step="any" min="0" value={amount}
        onChange={(event) => setAmount(event.target.value)} /></label>
      <label className="grid gap-1"><span>{t.unit}</span><input value={unit} onChange={(event) => setUnit(event.target.value)} /></label>
      {!hasOrder && <label className="grid gap-1"><span>{t.currency}</span><input value={curr} maxLength={3}
        onChange={(event) => setCurr(event.target.value)} /></label>}
      <Busy type="submit" className="btn btn-sm" busy={busy} disabled={!ready}>{t.add}</Busy>
    </form>
    {error && <p className="help" role="alert">{t.error}</p>}
  </details>;
}
