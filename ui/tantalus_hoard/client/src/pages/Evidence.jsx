import { Provenance } from "./Channels.jsx";
import { DomainFields, DomainSummary, domainOptions } from "./Domains.jsx";
import React, { useState } from "react";
import "./Spaces.css";
import { api } from "../api.js";
import { ErrorBox, ExtLink } from "../components/ui.jsx";

export function Evidence({space, rows, t, query="", rules={}, research=false, channels}){
  const scoped=Object.keys(rules).length>0;
  const [manual,write]=useState("");
  const typed=manual.split("\n").map(v=>v.trim()).filter(Boolean);
  const [results,set]=useState(null), [busy,wait]=useState(false), [error,warn]=useState(null);
  const [keys,choose]=useState([]);
  const count=keys.length+typed.length;
  const states={
    paper_unconfirmed:t("Título sin confirmar","Unconfirmed title"), outside_domains:t("Fuera de los dominios","Outside domains"), readable:t("Página leída","Page read"),blocked:t("Acceso limitado","Blocked"),
    outside_dates:t("Fuera del periodo","Outside date range"),date_unconfirmed:t("Publicación sin confirmar","Publication date unconfirmed"),
    suspect:t("Revisar contenido","Check content"), redirect:t("Redirección","Redirect"), stale:t("Lectura antigua","Stale")
  };
  async function submit(e){
    e.preventDefault();
    const f=new FormData(e.currentTarget);
    const queries=f.get("questions").split("\n").map(x=>x.trim()).filter(Boolean);
    wait(true);warn(null);set(null);
    try {
      const selection=research ? {
        channels:f.getAll("channel"),language:f.get("language").trim(),limit:Number(f.get("limit")),
        read_budget:Number(f.get("read_budget")),fresh:f.has("fresh"),prefer_open_pdf:f.has("prefer_open_pdf")
      } : space ? {space_id:space.space_id,keys} : {urls:[...keys.map(k=>rows.find(r=>r.key===k).url),...typed]};
      if(!research) selection.follow_links=Number(f.get("follow_links"));
      if(research&&!selection.channels.length) throw new Error(t("Selecciona al menos un canal.","Select at least one channel."));
      const result=await api.call(research?"web_research":space?"search_space_evidence":"web_evidence",{...selection,queries,...(scoped ? rules : domainOptions(f)),
        exact:f.has("exact"),resolve_doi:f.has("resolve_doi"),published_from:f.get("published_from"),published_through:f.get("published_through")});
      set({...result,filters:scoped?rules:domainOptions(f)});
    } catch(e){warn(e);} finally {wait(false);}
  }
  return <details className="panel space-y-3 ss-evidence">
    <summary className="cursor-pointer font-semibold">{research?t("Investigar por preguntas","Research by question"):t("Contrastar fuentes","Compare sources")}</summary>
    <p className="help">{research?t("Busca fuentes públicas y lee más páginas si faltan coincidencias. Se priorizan las preguntas pendientes. No se guarda ninguna ficha.","Search public sources and read more pages when matches are missing. Uncovered questions take priority. No card is saved."):t("Selecciona hasta cinco enlaces HTTPS públicos sin credenciales. Magellan abre las páginas y busca los pasajes. No se envían las notas ni se modifican las fichas.", "Select up to five public HTTPS links without credentials. Magellan reads the pages and locates passages. Notes stay private and entries are unchanged.")}</p>
    <form className="space-y-2" onSubmit={submit} onChange={()=>{set(null);warn(null)}}>
      <fieldset disabled={busy} className="space-y-2">
        {research && <>
          <div className="ss-actions">{Object.entries({web:"Web", news:t("Noticias","News"), papers:t("Estudios","Papers"), code:t("Código","Code"),images:t("Imágenes","Images"),videos:t("Vídeos","Videos")}).map(([value,label])=>
            <label key={value} className="ss-check"><input type="checkbox" name="channel" value={value}
              defaultChecked={(channels?.length?channels:["web"]).includes(value)}/>{label}</label>)}</div>
          <div className="ss-pair">
            <label>{t("Fuentes que mostrar","Sources to display")}<input className="field" type="number" name="limit" min="1" max="5" defaultValue="4" required/></label>
            <label>{t("Páginas que comprobar","Pages to check")}<input className="field" type="number" name="read_budget" min="1" max="12" defaultValue="8" required/></label>
          </div>
          <label>{t("Idioma del índice web o de vídeos","Web or video index locale")}<input className="field" name="language" placeholder="es-ES" maxLength={5}/></label>
          <label className="ss-check"><input type="checkbox" name="prefer_open_pdf"/>{t("Priorizar documentos abiertos en Estudios","Prefer open documents in Papers")}</label>
          <label className="ss-check"><input type="checkbox" name="fresh"/>{t("Renovar resultados","Refresh results")}</label>
        </>}
        {scoped ? <DomainSummary t={t} rules={rules}/> : <DomainFields t={t}/>}
        {rows.map(x=><label key={x.key} className="ss-check">
          <input type="checkbox" checked={keys.includes(x.key)} disabled={!x.url.startsWith("https://") || (count>=5&&!keys.includes(x.key))}
            onChange={e=>choose(e.target.checked?[...keys,x.key]:keys.filter(k=>k!==x.key))}/>
          <span>{x.title}<small className="block help">{x.url}</small></span>
        </label>)}
        {!space && !research && <label>{t("Enlaces públicos adicionales, uno por línea","Additional public links, one per line")}
          <textarea className="field" rows={2} name="urls" value={manual} maxLength={7504} onChange={e=>write(e.target.value)} placeholder="https://…"/>
        </label>}
        {!research && <label>{t("Páginas adicionales enlazadas desde las fuentes del mismo sitio","Additional pages linked from sources on the same site")}
          <select className="field" name="follow_links" defaultValue="0">
            <option value="0">{t("Solo la selección","Selected sources only")}</option>
            {[1,2,3,4,5,6].map(n=><option key={n} value={n}>{t("Hasta ","Up to ")}{n}</option>)}
          </select>
        </label>}
        {count>5 && <p role="alert">{t("Selecciona como máximo cinco fuentes.","Choose at most five sources.")}</p>}
        <label>{t("Hasta tres consultas, una por línea","Up to three passage queries, one per line")}
          <textarea className="field" rows={3} name="questions" defaultValue={(space?.query||query).slice(0,180)} maxLength={542} required/>
        </label>
        <label className="ss-check"><input type="checkbox" name="resolve_doi"/>{t("Leer destinos que declaren el mismo DOI","Read destinations declaring the same DOI")}</label>
        <label className="ss-check"><input type="checkbox" name="exact"/>{t("Frases exactas","Exact phrases")}</label>
        <div className="ss-pair">
          <label>{t("Publicado desde","Published from")}<input className="field" type="date" name="published_from"/></label>
          <label>{t("Publicado hasta","Published through")}<input className="field" type="date" name="published_through"/></label>
        </div>
        <button className="btn btn-primary" disabled={!research&&(!count||count>5)}>{busy?t("Leyendo…","Reading…"):research?t("Investigar","Research"):t("Leer selección","Read selection")+" · "+count}</button>
      </fieldset>
    </form>
    <ErrorBox error={error}/>
    {results && <section aria-live="polite" className="space-y-3">
      <p>{results.read_count} / {results.rows.length} {t("fuentes leídas","sources read")} · {results.omitted} {t("pasajes omitidos","omitted passages")}</p>
      {research && <>
        <p>{results.attempted} {t("intentos","attempts")} · {results.skipped} {t("fuentes omitidas","skipped sources")} · {results.provider_issues} {t("errores de proveedor","provider errors")}</p>
      </>}
      {results.citation_ranks && <ol>{results.queries.map((q,i)=><li key={i}>{q} · {results.citation_ranks[i].length?t("Citas en fuentes ","Citations in sources ")+results.citation_ranks[i].join(", "):t("Sin cita completa","No full citation")}</li>)}</ol>}
      {results.rows.map((row,i)=><article className="panel space-y-2" key={row.key}>
        <strong>{(research?row.key:i+1)+" · "}{row.title||row.url}</strong> <ExtLink href={row.url}>{t("Fuente","Source")} ↗</ExtLink>
        {row.via&&<p>{t("Enlace de la fuente ","Link from source ")}{row.via.parent_rank} · {t("consulta ","query ")}{row.via.query_index} · {row.via.anchor}</p>}
        {row.discovery&&<Provenance source={row.discovery} t={t}/>}
        {row.matched_paper_title&&<p>{t("Título cotejado en la página ","Title matched on page ")}{row.title_page}
          {row.discovery?.open_pdf&&" · "+Object.values(row.discovery.open_pdf).filter(Boolean).join(" · ")}</p>}
        {row.resolved_doi&&<p><ExtLink href={row.final_url}>DOI · {row.resolved_doi} ↗</ExtLink></p>}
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
          <Citation key={row.snapshot+"-"+x.start} row={row} passage={x} filters={results.filters} t={t}/>
        </div>)}
        {row.snapshot&&<details><summary>{t("Referencia de lectura","Reading reference")}</summary>
          <small>SHA-256 · {row.text_sha256}<br/>Magellan · {row.snapshot}</small>
          {row.file_sha256&&<small className="block help">{t("Archivo","File")} · SHA-256 {row.file_sha256}</small>}
          {row.caption_sha256&&<small className="block help">WebVTT · SHA-256 {row.caption_sha256}</small>}
        </details>}
      </article>)}
      <p className="help">{t("El contenido procede de terceros. Verifica los datos antes de cambiar una ficha.", "Pages are third-party statements. Check the facts before updating an entry.")}</p>
    </section>}
  </details>
}

function Citation({row, passage, filters, t}){
  const [detail,show]=useState(null), [busy,wait]=useState(false), [error,warn]=useState(null);
  async function check(){
    wait(true);warn(null);
    try {
      const result=await api.call("web_citation", {
        ...filters,url:row.url,snapshot:row.snapshot,text_sha256:row.text_sha256,
        start:passage.start,end:passage.end,text:passage.text
      });
      show(result);
    } catch(e){warn(e);} finally {wait(false);}
  }
  return <div className="space-y-1">
    <button type="button" className="btn" disabled={busy} onClick={detail?()=>show(null):check}>
      {busy?t("Comprobando…","Checking…"):detail?t("Ocultar contexto","Hide context"):t("Cotejar cita y ver contexto","Check quote and show context")}
    </button>
    <ErrorBox error={error}/>
    {detail?.verified&&<div aria-live="polite">
      <small>{t("La cita coincide con la lectura original.","The quotation matches the original reading.")}
        {detail.page&&" · "+t("Página ","Page ")+detail.page}</small>
      <blockquote style={{whiteSpace:"pre-wrap",overflowWrap:"anywhere"}}>{detail.before}<mark>{detail.text}</mark>{detail.after}</blockquote>
    </div>}
  </div>;
}
