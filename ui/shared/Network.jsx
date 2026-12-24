// Without a network: since when what is shown was kept, what waits to go out, and what was refused once it came back.
import React, { useEffect, useState } from "react";
import { isWaiting, waiting } from "../../hermes_hoard/web/outbox.js";

const COPY = {
  es: { off: (when) => `Sin red. Así estaba ${when}.`, queue: (n) => n === 1 ? "1 cambio por enviar." : `${n} cambios por enviar.`, lost: "No se ha podido guardar", idle: "la función está apagada", ok: "Vale", retry: "Reintentar",
    shipment_received: "Recibido", shipment_reopen: "Volver a seguir", shipment_waiting: "Aún no ha llegado", checkin_done: "Check-in", events_mark_seen: "Visto", trip_preparation_set: "Preparativo" },
  en: { off: (when) => `No network. As it was ${when}.`, queue: (n) => n === 1 ? "1 change waiting to be sent." : `${n} changes waiting to be sent.`, lost: "Could not be saved", idle: "the function is off", ok: "OK", retry: "Retry",
    shipment_received: "Received", shipment_reopen: "Follow again", shipment_waiting: "Not here yet", checkin_done: "Check-in", events_mark_seen: "Seen", trip_preparation_set: "Preparation" },
};

/** True while an action over this thing waits for the network. */
export function useWaiting(match) {
  const [, look] = useState(0);
  useEffect(() => {
    const change = () => look((n) => n + 1);
    document.addEventListener("hermes-outbox", change);
    return () => document.removeEventListener("hermes-outbox", change);
  }, []);
  return isWaiting(match);
}

export function Network({ lang, onChange }) {
  const copy = COPY[lang === "en" ? "en" : "es"];
  const [kept, setKept] = useState(0);
  const [queue, setQueue] = useState(waiting);
  const [lost, setLost] = useState([]);
  useEffect(() => {
    const on = { "hermes-kept": (e) => setKept(e.detail.kept), "hermes-outbox": (e) => setQueue(e.detail.waiting), "hermes-outbox-sent": () => onChange(),
      "hermes-outbox-refused": (e) => { setLost((old) => [...old, ...e.detail.refused]); onChange(); } };
    const back = () => onChange();
    for (const [name, run] of Object.entries(on)) document.addEventListener(name, run);
    for (const name of ["online", "offline"]) window.addEventListener(name, back);
    return () => {
      for (const [name, run] of Object.entries(on)) document.removeEventListener(name, run);
      for (const name of ["online", "offline"]) window.removeEventListener(name, back);
    };
  }, [onChange]);
  const when = kept && new Intl.DateTimeFormat(lang === "en" ? "en-GB" : "es-ES", { weekday: "short", hour: "2-digit", minute: "2-digit" }).format(kept);
  return (
    <>
      {(kept > 0 || queue > 0) && (
        <div className="banner banner-warn mb-4" role="status">
          {[kept > 0 && copy.off(when), queue > 0 && copy.queue(queue)].filter(Boolean).join(" ")}{" "}
          <button type="button" className="btn-link" onClick={onChange}>{copy.retry}</button>
        </div>
      )}
      {lost.length > 0 && (
        <div className="banner banner-danger mb-4" role="alert">
          {copy.lost}: {lost.map(({ name, why }) => `${copy[name] || name} (${why === "module_disabled" ? copy.idle : why.replace(/\.$/, "")})`).join(", ")}.{" "}
          <button type="button" className="btn-link" onClick={() => setLost([])}>{copy.ok}</button>
        </div>
      )}
    </>
  );
}
