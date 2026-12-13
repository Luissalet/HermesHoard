import { DomainFields, DomainSummary, domainOptions } from "./Domains.jsx";
import React, { useState } from "react";
import "./Spaces.css";
import { api } from "../api.js";
import { ErrorBox, ExtLink } from "../components/ui.jsx";

export function Evidence({space, rows, t, query="", rules={}}){
  const scoped=Object.keys(rules).length>0;
  const [manual,write]=useState("");
  const typed=manual.split("\n").map(v=>v.trim()).filter(Boolean);
  const [results,set]=useState(null), [busy,wait]=useState(false), [error,warn]=useState(null);
  const [keys,choose]=useState([]);
  const count=keys.length+typed.length;
  const states={
    outside_domains:t("Fuera de los dominios","Outside domains"), readable:t("Página leída","Page read"),blocked:t("Acceso limitado","Blocked"),
    outside_dates:t("Fuera del periodo","Outside date range"),date_unconfirmed:t("Publicación sin confirmar","Publication date unconfirmed"),
    suspect:t("Revisar contenido","Check content"), redirect:t("Redirección","Redirect"), stale:t("Lectura antigua","Stale")
  };
  async function submit(e){
    e.preventDefault();
    const f=new FormData(e.currentTarget);
    const queries=f.get("questions").split("\n").map(x=>x.trim()).filter(Boolean);
    wait(true);warn(null);set(null);
    try {
      const selection=space ? {space_id:space.space_id,keys} : {urls:[...keys.map(k=>rows.find(r=>r.key===k).url),...typed]};
      const result=await api.call(space?"search_space_evidence":"web_evidence",{...selection,queries,...(scoped ? rules : domainOptions(f)),
        exact:f.has("exact"),published_from:f.get("published_from"),published_through:f.get("published_through")});
      set(result);
    } catch(e){warn(e);} finally {wait(false);}
  }
  return <details className="panel space-y-3 ss-evidence">
    <summary className="cursor-pointer font-semibold">{t("Contrastar fuentes","Compare sources")}</summary>
    <p className="help">{t("Selecciona hasta cinco enlaces HTTPS públicos sin credenciales. Magellan abre las páginas y busca los pasajes. No se envían las notas ni se modifican las fichas.", "Select up to five public HTTPS links without credentials. Magellan reads the pages and locates passages. Notes stay private and entries are unchanged.")}</p>
    <form className="space-y-2" onSubmit={submit} onChange={()=>{set(null);warn(null)}}>
      <fieldset disabled={busy} className="space-y-2">
        {scoped ? <DomainSummary t={t} rules={rules}/> : <DomainFields t={t}/>}
        {rows.map(x=><label key={x.key} className="ss-check">
          <input type="checkbox" checked={keys.includes(x.key)} disabled={!x.url.startsWith("https://") || (count>=5&&!keys.includes(x.key))}
            onChange={e=>choose(e.target.checked?[...keys,x.key]:keys.filter(k=>k!==x.key))}/>
          <span>{x.title}<small className="block help">{x.url}</small></span>
        </label>)}
        {!space && <label>{t("Enlaces públicos adicionales, uno por línea","Additional public links, one per line")}
          <textarea className="field" rows={2} name="urls" value={manual} maxLength={7504} onChange={e=>write(e.target.value)} placeholder="https://…"/>
        </label>}
        {count>5 && <p role="alert">{t("Selecciona como máximo cinco fuentes.","Choose at most five sources.")}</p>}
        <label>{t("Hasta tres consultas, una por línea","Up to three passage queries, one per line")}
          <textarea className="field" rows={3} name="questions" defaultValue={(space?.query||query).slice(0,180)} maxLength={542} required/>
        </label>
        <label className="ss-check"><input type="checkbox" name="exact"/>{t("Frases exactas","Exact phrases")}</label>
        <div className="ss-pair">
          <label>{t("Publicado desde","Published from")}<input className="field" type="date" name="published_from"/></label>
          <label>{t("Publicado hasta","Published through")}<input className="field" type="date" name="published_through"/></label>
        </div>
        <button className="btn btn-primary" disabled={!count||count>5}>{busy?t("Leyendo…","Reading…"):t("Leer selección","Read selection")} · {count}</button>
      </fieldset>
    </form>
    <ErrorBox error={error}/>
    {results && <section aria-live="polite" className="space-y-3">
      <p>{results.read_count} / {results.rows.length} {t("fuentes leídas","sources read")} · {results.omitted} {t("pasajes omitidos","omitted passages")}</p>
      {results.rows.map(row=><article className="panel space-y-2" key={row.key}>
        <strong>{row.title||row.url}</strong> <ExtLink href={row.url}>{t("Fuente","Source")} ↗</ExtLink>
        <p>{states[row.state]||row.state}
          {row.published&&" · "+t("Publicación","Published")+" "+row.published}
          {row.modified&&" · "+t("Actualización","Updated")+" "+row.modified}
          {row.date_conflict&&" · "+t("Fechas contradictorias","Conflicting dates")}
          {(row.partial||row.source_truncated)&&" · "+t("Lectura parcial","Partial reading")}
        </p>
        {row.state==="readable"&&!row.passages.length&&<p>{t("Sin pasajes seleccionados","No passages selected")}</p>}
        {row.passages.map((x,i)=><div key={i}>
          <b>{results.queries[x.query_index-1]}</b>
          {x.match==="partial"&&<small> · {t("Coincidencia parcial","Partial match")}</small>}
          <blockquote>{x.text}</blockquote>
          {x.time_range && <small className="block help">{x.time_range.start_ms} – {x.time_range.end_ms} ms · WebVTT</small>}
          <small>{x.page&&t("Página ","Page ")+x.page+" · "}[{x.start}, {x.end})</small>
        </div>)}
        {row.snapshot&&<details><summary>{t("Referencia de lectura","Reading reference")}</summary>
          <small>SHA-256 · {row.text_sha256}<br/>Magellan · {row.snapshot}</small>
          {row.caption_sha256&&<small className="block help">WebVTT · SHA-256 {row.caption_sha256}</small>}
        </details>}
      </article>)}
      <p className="help">{t("El contenido procede de terceros. Verifica los datos antes de cambiar una ficha.", "Pages are third-party statements. Check the facts before updating an entry.")}</p>
    </section>}
  </details>
}
