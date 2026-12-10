import React, { useEffect, useRef, useState } from "react";
import { useApp } from "../context.js";
import { locale } from "../format.js";
import { Busy, Field } from "./ui.jsx";
import DepartureAgenda from "./DepartureAgenda.jsx";

const copy = {
  es: { title: "Aviso de salida", time: "Fecha y hora local", empty: "Elige a qué hora quieres ponerte en marcha.",
    planned: "Pendiente", done: "Completado", cancelled: "Cancelado", complete: "Completar aviso",
    cancel: "Cancelar aviso", error: "No se ha podido guardar el aviso. Reinténtalo." },
  en: { title: "Departure reminder", time: "Local date and time", empty: "Choose when you want to set off.",
    planned: "Planned", done: "Completed", cancelled: "Cancelled", complete: "Complete reminder",
    cancel: "Cancel reminder", error: "Could not save the reminder. Try again." },
};

function localInput(start) {
  if (!start) return "";
  const time = new Date(start);
  return new Date(time.getTime() - time.getTimezoneOffset() * 60000).toISOString().slice(0, 16);
}

export default function DeparturePlan({ segment, onChanged, focused }) {
  const { t, lang } = useApp();
  const labels = copy[lang] || copy.es;
  const [plan, setPlan] = useState(segment.extra?.departure_plan);
  const [start, setStart] = useState(localInput(plan?.start));
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(false);
  const panel = useRef(null);

  useEffect(() => setPlan(segment.extra?.departure_plan), [segment.extra?.departure_plan]);
  useEffect(() => setStart(localInput(plan?.start)), [plan?.start]);
  useEffect(() => {
    if (!focused) return;
    panel.current.open = true;
    const frame = requestAnimationFrame(() => {
      const summary = panel.current?.querySelector("summary");
      summary?.focus({ preventScroll: true });
      summary?.scrollIntoView({ block: "center" });
    });
    return () => cancelAnimationFrame(frame);
  }, [focused]);

  async function save(state) {
    setBusy(true);
    setError(false);
    try {
      const body = { segment: segment.id, state };
      if (state === "planned") body.start = new Date(start).toISOString();
      const response = await fetch("/api/segment-departure-plan", {
        method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body),
      });
      if (!response.ok) throw new Error();
      setPlan(await response.json());
      await onChanged();
    } catch {
      setError(true);
    } finally {
      setBusy(false);
    }
  }

  return <details ref={panel}>
    <summary className="font-medium">
      {labels.title}
      {plan && <span className="help"> · {new Intl.DateTimeFormat(locale(lang), { dateStyle: "medium", timeStyle: "short" }).format(new Date(plan.start))} · {labels[plan.state]}</span>}
    </summary>
    <form className="mt-2 space-y-2" onSubmit={(event) => { event.preventDefault(); save("planned"); }}>
      {!plan && <p className="help">{labels.empty}</p>}
      <Field label={labels.time} className="w-full max-w-xs">
        <input className="field min-w-0" type="datetime-local" value={start} onChange={(event) => setStart(event.target.value)} required />
      </Field>
      <div className="flex flex-wrap gap-2">
        <Busy type="submit" className="btn btn-sm" busy={busy} disabled={!start}>{t("save")}</Busy>
        {plan?.state === "planned" && <>
          <button type="button" className="btn btn-sm" onClick={() => save("done")} disabled={busy}>{labels.complete}</button>
          <button type="button" className="btn btn-sm" onClick={() => save("cancelled")} disabled={busy}>{labels.cancel}</button>
        </>}
      </div>
      {error && <p className="help" role="alert">{labels.error}</p>}
    </form>
    {plan && <DepartureAgenda segment={segment.id} plan={plan} onChanged={onChanged} />}
  </details>;
}
