import { DomainFields, domainOptions } from "./Domains.jsx";
import React, { useState } from "react";
import { api } from "../api.js";
import { ErrorBox } from "../components/ui.jsx";

const labels = t => ({
  web:"Web", news:t("Noticias","News"), papers:t("Estudios","Papers"),
  code:t("Código","Code"), images:t("Imágenes","Images"), videos:t("Vídeos","Videos")
});

export function indexOptions(f) {
  const values=(f.get("language")||"").split(/[,\s]+/).filter(Boolean);
  return values.length>1 ? {languages:values} : {language:values[0]||""};
}

export function IndexField({t}){
  return <label>{t("Idiomas del índice web (hasta tres, vídeos solo el primero)","Web index locales (up to three, videos use the first)")}
    <input className="field" name="language" maxLength={24} placeholder="es-ES, en, ja"/>
  </label>;
}

export function Provenance({source, t}) {
  const names = labels(t);
  const d = source.duration_seconds;
  return <small className="ss-origin">
    {source.channels.map(ch => names[ch]).join(" + ")} · {[
      source.provider || source.engine, (source.index_locales?.length || source.language) && t("Índice ","Index ")+(source.index_locales?.join(", ")||source.language), source.author || source.creator, source.authors?.join(", "),
      source.doi, source.license, d && Math.floor(d/60)+":"+String(d%60).padStart(2,"0")+" min",
      source.metadata_status==="indexed" && t("Solo índice","Index only")
    ].filter(Boolean).join(" · ")}
  </small>;
}

export function Channels({space, t, refresh, busy, wait}) {
  const [selected, choose] = useState(["web"]);
  const [report, show] = useState(null);
  const [error, fail] = useState(null);
  const names = labels(t);
  const paged = selected.every(c=>["web","images","videos"].includes(c));
  const localized = selected.some(c=>["web","videos"].includes(c));

  async function submit(e) {
    e.preventDefault();
    if (busy || !selected.length) return;
    const f = new FormData(e.currentTarget);
    wait(true); fail(null); show(null);
    try {
      const result = await api.call("search_space_scan", {
        ...domainOptions(f), space_id:space.space_id, channels:selected, page:Number(f.get("page") || 1),
        ...indexOptions(f)
      });
      show(result);
      refresh(n=>n+1);
    } catch (e) {fail(e);} finally {wait(false);}
  }
  return <details className="panel space-y-3 ss-channels">
    <summary className="cursor-pointer font-semibold">{t("Buscar por canales","Search by channel")}</summary>
    <p>{t("Magellan recibe la consulta pública y las opciones de esta búsqueda. Las pistas nuevas quedan pendientes de revisión. La búsqueda diaria sigue igual.",
      "Magellan receives the public query and these search options. New leads await review. Daily search is unchanged.")}</p>
    <form onSubmit={submit} onChange={()=>{show(null);fail(null);}}>
      <fieldset disabled={busy} className="space-y-3">
        <legend className="sr-only">{t("Canales","Channels")}</legend>
        <div className="ss-actions">{Object.entries(names).map(([v, name])=>
          <label key={v} className="ss-check">
            <input type="checkbox" name="channel" value={v} checked={selected.includes(v)}
              onChange={e=>choose(e.target.checked ? [...selected,v] : selected.filter(c=>c!==v))}/>
            {name}
          </label>)}</div>
        <DomainFields t={t}/>
        <div className="ss-actions">
          {localized && <IndexField t={t}/>}
          {paged && <label>{t("Página","Page")}
            <input className="field" name="page" type="number" defaultValue="1" min="1" max="10"/>
          </label>}
          <button type="submit" className="btn btn-primary" disabled={!selected.length}>
            {busy ? "…" : t("Buscar con Magellan","Search with Magellan")}
          </button>
        </div>
      </fieldset>
    </form>
    <ErrorBox error={error}/>
    {report && <div aria-live="polite">
      {report.issue==="changed" ? t("La tarjeta ha cambiado. Repite la búsqueda.","The card has changed. Search again.") : <>
        <strong>{t("Pistas nuevas","New leads")} · {report.added}</strong>
        <p>{Object.entries(report.added_by_channel).map(([c,n])=>names[c]+" "+n).join(" · ")}</p>
        <small>{t("Una pista puede aparecer en varios canales.","A lead can appear in multiple channels.")}</small>
        <small>{t("Ya guardadas","Already saved")} {report.duplicates} · {t("Descartadas por los filtros","Filtered out")} {report.skipped}</small>
        {report.issue && <p>{t("Consulta incompleta. Incidencias de proveedores","Partial search. Provider issues")} · {report.provider_issues}</p>}
      </>}
    </div>}
  </details>;
}
