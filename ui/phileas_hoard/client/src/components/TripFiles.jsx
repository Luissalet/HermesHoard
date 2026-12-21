import React from "react";
import { useApp } from "../context.js";
import { api } from "../api.js";
import { Busy, Section, useBusy } from "./ui.jsx";

// The viewer and the picker are the host's (/static/files.js): the same ones as on the home page.
const shared = () => import(/* @vite-ignore */ document.querySelector('script[src*="/shell.js"]').src.replace("shell.js", "files.js"));

export function useTripFiles(onChanged) {
  const { toastError, notify } = useApp();
  const [busy, run] = useBusy();
  return {
    busy: busy.file,
    open: async (file) => (await shared()).openFile(file),
    add: (where) => run("file", async () => {
      const file = await (await shared()).addFile(where).catch((error) => { toastError(error); return null; });
      if (file) { notify(file.name); await onChanged(); }
    }),
  };
}

export default function TripFiles({ trip, files, segments, onChanged }) {
  const { t, confirm } = useApp();
  const { busy, open, add } = useTripFiles(onChanged);
  const [working, run] = useBusy();
  const remove = async (file) => {
    if (!await confirm({ title: t("file_delete"), message: file.name })) return;
    run(file.id, async () => { await api.call("trip_file_delete", { file: file.id, confirm: true }); await onChanged(); });
  };
  const move = (file, segment) => run(file.id, async () => { await api.call("trip_file_update", { file: file.id, segment }); await onChanged(); });
  return (
    <Section id="sec-files" title={t("sec_files")} count={files.length || null} actions={<Busy className="btn btn-sm" busy={busy} onClick={() => add({ trip: trip.id })}>{t("file_add")}</Busy>}>
      {files.length > 0 && (
        <ul className="lista">
          {files.map((f) => (
            <li key={f.id} className="fila">
              <button type="button" className="fila-que text-left" style={{ background: "none", border: 0, padding: 0, cursor: "pointer" }} onClick={() => open(f)}><b>{f.name}</b></button>
              <span className="flex items-center gap-2">
                <select className="field" style={{ width: "min(190px, 38vw)" }} aria-label={`${t("file_of")}: ${f.name}`} value={f.segment_id || ""} disabled={working[f.id]} onChange={(e) => move(f, e.target.value)}>
                  <option value="">{t("file_whole_trip")}</option>
                  {segments.map((s) => <option key={s.id} value={s.id}>{s.label}</option>)}
                </select>
                <button type="button" className="btn btn-sm btn-danger" onClick={() => remove(f)}>{t("delete")}</button>
              </span>
            </li>
          ))}
        </ul>
      )}
    </Section>
  );
}
