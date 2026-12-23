// The boarding passes, tickets and vouchers kept with a trip.
import React, { useRef, useState } from "react";
import { api } from "../api.js";
import { useApp } from "../context.js";
import { Busy, Field, Section, useBusy } from "./ui.jsx";

const COPY = {
  es: { title: "Archivos", add: "Añadir archivo", where: "Guardar en", whole: "Todo el viaje", open: "Abrir", empty: "Ningún archivo todavía.",
    remove: "Borrar", ask: "Borrar archivo", said: (name) => `Se borra «${name}» de este viaje.`, saved: "Archivo guardado", gone: "Archivo borrado" },
  en: { title: "Files", add: "Add a file", where: "Keep with", whole: "The whole trip", open: "Open", empty: "No files yet.",
    remove: "Delete", ask: "Delete file", said: (name) => `"${name}" is deleted from this trip.`, saved: "File saved", gone: "File deleted" },
};

export default function TripFiles({ tripId, files, segments, onChanged }) {
  const { lang, notify, confirm } = useApp();
  const copy = COPY[lang === "en" ? "en" : "es"];
  const [busy, run] = useBusy();
  const [segment, setSegment] = useState("");
  const input = useRef(null);
  const add = (event) => {
    const [file] = event.target.files;
    event.target.value = "";
    if (!file) return;
    run("add", async () => {
      const query = new URLSearchParams({ name: file.name, ...(segment ? { segment } : { trip: tripId }) });
      const response = await fetch(`/shipments/api/trip-files?${query}`, {
        method: "POST", headers: { "Content-Type": file.type || "application/octet-stream", "X-Hoard-Request": "1" }, body: file,
      });
      const data = await response.json();
      if (!response.ok) throw new Error([data.error, data.hint].filter(Boolean).join(". "));
      notify(copy.saved);
      await onChanged();
    });
  };
  const remove = async (file) => {
    if (!(await confirm({ title: copy.ask, message: copy.said(file.name), confirmLabel: copy.remove }))) return;
    run(file.id, async () => { await api.call("trip_file_delete", { file: file.id, confirm: true }); notify(copy.gone); await onChanged(); });
  };
  const where = (file) => segments.find((s) => s.id === file.segment_id)?.label;
  return (
    <Section id="sec-files" title={copy.title} count={files.length || undefined}>
      <div className="panel space-y-2">
        {files.length === 0 ? <p className="help">{copy.empty}</p> : (
          <ul className="m-0 list-none space-y-1 p-0">
            {files.map((file) => (
              <li key={file.id} className="flex min-w-0 flex-wrap items-center gap-2">
                <span style={{ overflowWrap: "anywhere" }}>{file.name}</span>
                {where(file) && <span className="help">{where(file)}</span>}
                <span className="ml-auto flex gap-2">
                  <a className="btn btn-sm" href={file.url} target="_blank" rel="noopener">{copy.open}</a>
                  <Busy className="btn btn-sm btn-danger" busy={busy[file.id]} onClick={() => remove(file)}>{copy.remove}</Busy>
                </span>
              </li>
            ))}
          </ul>
        )}
        <div className="flex flex-wrap items-end gap-2">
          {segments.length > 0 && (
            <Field label={copy.where} className="w-[240px] max-w-full">
              <select className="field" value={segment} onChange={(e) => setSegment(e.target.value)}>
                <option value="">{copy.whole}</option>
                {segments.map((s) => <option key={s.id} value={s.id}>{s.label}</option>)}
              </select>
            </Field>
          )}
          <Busy className="btn btn-sm" busy={busy.add} onClick={() => input.current.click()}>{copy.add}</Busy>
          <input ref={input} type="file" hidden accept="application/pdf,image/*,.pkpass,.ics,.txt,.gpx" onChange={add} />
        </div>
      </div>
    </Section>
  );
}
