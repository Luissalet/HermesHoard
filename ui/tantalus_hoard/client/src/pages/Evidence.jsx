import { Provenance, IndexField, indexOptions } from "./Channels.jsx";
import { DomainFields, DomainSummary, domainOptions } from "./Domains.jsx";
import React, { useState } from "react";
import "./Spaces.css";
import { api } from "../api.js";
import { ErrorBox, ExtLink } from "../components/ui.jsx";

function partsOf(input){
  return (input||"").split("\n").map(v=>v.trim()).filter(Boolean);
}
function Parts({name,t,initial=[]}){
  return <label>{t("Apartados de la pregunta (opcional)","Question parts (optional)")}
    <textarea name={name} className="field" rows={2} maxLength={563} defaultValue={initial.join("\n")} placeholder={t("Un dato por línea, hasta cuatro","One fact per line, up to four")}/>
    <small className="block help">{t("Cada apartado usa citas numeradas y un dato literal. Revisa si responde a lo pedido.","Each part uses numbered quotes and a literal value. Check that it answers the question.")}</small>
  </label>;
}

export function Evidence({space, rows, t, query="", rules={}, research=false, channels}){
  const scoped=Object.keys(rules).length>0;
  const [manual,write]=useState("");
  const typed=manual.split("\n").map(v=>v.trim()).filter(Boolean);
  const [results,set]=useState(null), [busy,wait]=useState(false), [error,warn]=useState(null);
  const [keys,choose]=useState([]);
  const [extras,add]=useState([]);
  const [carry,retain]=useState([]);
  const researchForm=React.useRef(null);
  function continueWith(draft){
    const form=researchForm.current;
    form.elements.questions.value=draft.queries.join("\n");
    form.elements.passage_queries.value=draft.passage_queries.join("\n");
    form.elements.plan_question.value=draft.question;
    form.elements.plan_parts.value=(draft.parts||[]).join("\n");
    retain(draft.passages);
    suggest(null);set(null);add([]);warn(null);
    form.elements.questions.focus();
  }
  const [proposal,suggest]=useState(null), [planning,prepare]=useState(false);
  async function plan(form){
    prepare(true);suggest(null);warn(null);
    try {
      const question=form.elements.plan_question.value.trim();
      if(question.length<2) throw new Error(t("Escribe una pregunta.","Enter a question."));
      const result=await api.call("web_research_plan",{question,suggest_sources:true,suggest_parts:form.elements.suggest_parts.checked,...(scoped?rules:domainOptions(new FormData(form)))});
      suggest(result);
    } catch(e){warn(e);} finally {prepare(false);}
  }
  function applyPlan(form){
    if(form.elements.apply_parts?.checked) form.elements.plan_parts.value=proposal.answer_parts.join("\n");
    if(form.elements.apply_sites?.checked) form.elements.preferred_domains.value=proposal.preferred_domains.join(", ");
    if(form.elements.apply_locales?.checked) form.elements.language.value=proposal.languages.join(", ");
    form.elements.questions.value=proposal.queries.join("\n");
    form.elements.passage_queries.value=proposal.passage_queries.join("\n");
    suggest(null);warn(null);set(null);add([]);retain([]);
  }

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
    wait(true);warn(null);set(null);add([]);
    try {
      const selection=research ? {
        channels:f.getAll("channel"),...indexOptions(f),limit:Number(f.get("limit")),
        read_budget:Number(f.get("read_budget")),fresh:f.has("fresh"),prefer_open_pdf:f.has("prefer_open_pdf")
      } : space ? {space_id:space.space_id,keys} : {urls:[...keys.map(k=>rows.find(r=>r.key===k).url),...typed]};
      if(research) {
        if(f.has("auto_answer")&&!carry.length) {
          selection.answer_question=f.get("plan_question").trim();
          const parts=partsOf(f.get("plan_parts"));
          if(parts.length) selection.answer_parts=parts;
          if(Array.from(selection.answer_question).length<2) throw new Error(t("Indica la pregunta en el plan.","Enter the question in the plan."));
        }
        const phrases=f.get("passage_queries").split("\n").map(x=>x.trim()).filter(Boolean);
        if(phrases.length) selection.passage_queries=phrases;
        const sites=f.get("preferred_domains").split(/[,\s]+/).filter(Boolean);
        if(sites.length) selection.preferred_domains=sites;
        const refs=f.get("seed_urls").split("\n").map(x=>x.trim()).filter(Boolean);
        if(refs.length>selection.limit) throw new Error(t("Aumenta las fuentes que mostrar o quita referencias.","Increase the result limit or remove references."));
        if(refs.length) selection.seed_urls=refs;
        const priority=Number(f.get("preferred_reads"));
        if(priority){
          if(!sites.length||priority+refs.length>=selection.limit)throw new Error(t("Indica dominios preferentes y deja espacio para otra fuente tras las referencias.","Enter preferred sites and allow room for one more result after references."));
          selection.preferred_reads=priority;
        }
      }
      if(!research) selection.follow_links=Number(f.get("follow_links"));
      if(!research&&!space&&f.get("section_id")?.trim()) {
        selection.section_id=f.get("section_id").trim();
        if(selection.urls.length!==1||selection.follow_links||f.has("resolve_doi")) throw new Error(t("Para una sección elige una página sin DOI ni enlaces adicionales.","Choose one page without DOI or extra links for a section."));
      }
      if(research&&!selection.channels.length) throw new Error(t("Selecciona al menos un canal.","Select at least one channel."));
      const result=await api.call(research?"web_research":space?"search_space_evidence":"web_evidence",{...selection,queries,...(scoped ? rules : domainOptions(f)),
        exact:f.has("exact"),resolve_doi:f.has("resolve_doi"),published_from:f.get("published_from"),published_through:f.get("published_through")});
      add(carry);retain([]);
      set({...result,parts:partsOf(f.get("plan_parts")),readingOptions:{published_from:f.get("published_from"),published_through:f.get("published_through"),resolve_doi:f.has("resolve_doi")},question:research?f.get("plan_question").trim():"",filters:scoped?rules:domainOptions(f)});
    } catch(e){warn(e);} finally {wait(false);}
  }
  return <details className="panel space-y-3 ss-evidence">
    <summary className="cursor-pointer font-semibold">{research?t("Investigar por preguntas","Research by question"):t("Contrastar fuentes","Compare sources")}</summary>
    <p className="help">{research?t("Busca fuentes públicas y lee más páginas si faltan coincidencias. Se priorizan las preguntas pendientes. No se guarda ninguna ficha.","Search public sources and read more pages when matches are missing. Uncovered questions take priority. No card is saved."):t("Selecciona hasta cinco enlaces HTTPS públicos sin credenciales. Magellan abre las páginas y busca los pasajes. No se envían las notas ni se modifican las fichas.", "Select up to five public HTTPS links without credentials. Magellan reads the pages and locates passages. Notes stay private and entries are unchanged.")}</p>
    <form ref={researchForm} className="space-y-2" onSubmit={submit} onChange={e=>{
      set(null);warn(null);
      if(["include_domains","exclude_domains","published_from","published_through"].includes(e.target.name)) retain([]);
    }}>
      <fieldset disabled={busy||planning} className="space-y-2">
        {carry.length>0&&<div className="ss-actions">
          <span>{carry.length} {t("pasajes anteriores para la próxima síntesis","earlier passages for the next synthesis")}</span>
          <button type="button" className="btn" onClick={()=>retain([])}>{t("Quitar pasajes anteriores","Remove earlier passages")}</button>
        </div>}
        {research && <>
          <details className="space-y-2">
            <summary>{t("Planificar a partir de una pregunta","Plan from a question")}</summary>
            <label>{t("Pregunta para el plan y la síntesis","Question for planning and synthesis")}
              <textarea name="plan_question" rows={2} className="field" maxLength={600} onChange={()=>suggest(null)}/>
            </label>
            <Parts name="plan_parts" t={t}/>
            <label className="ss-check">
              <input type="checkbox" name="suggest_parts" onChange={()=>suggest(null)}/>{t("Proponer apartados","Suggest question parts")}
            </label>
            <button type="button" className="btn" onClick={e=>plan(e.currentTarget.form)}>
              {planning?t("Preparando…","Preparing…"):t("Proponer búsquedas","Suggest searches")}
            </button>
            {proposal&&<div className="space-y-2 break-words" aria-live="polite">
              <strong>{t("Consultas públicas propuestas","Proposed public queries")}</strong>
              <ol>{proposal.queries.map(v=><li key={v}>{v}</li>)}</ol>
              {!!proposal.passage_queries.length&&<>
                <strong>{t("Frases locales","Local phrases")}</strong>
                <ul>{proposal.passage_queries.map(v=><li key={v}>{v}</li>)}</ul>
              </>}
              {!!proposal.answer_parts?.length&&<>
                <strong>{t("Apartados propuestos","Suggested parts")}</strong>
                <ol>{proposal.answer_parts.map(v=><li key={v}>{v}</li>)}</ol>
                <label className="ss-check">
                  <input type="checkbox" name="apply_parts"/>{t("Sustituir los apartados por estos","Replace question parts with these")}
                </label>
              </>}
              {proposal.answer_parts?.length===0&&<p>{t("Sin propuesta de apartados. Puedes escribirlos arriba.","No parts suggested. You can enter them above.")}</p>}
              {!!proposal.preferred_domains?.length&&<label className="ss-check">
                <input type="checkbox" name="apply_sites"/>{t("Usar estos dominios preferentes","Use these preferred domains")} · {proposal.preferred_domains.join(", ")}
              </label>}
              {!!proposal.languages?.length&&<label className="ss-check">
                <input type="checkbox" name="apply_locales"/>{t("Usar estos índices","Use these index locales")} · {proposal.languages.join(", ")}
              </label>}
              <p>{t("Al aceptar se sustituyen las consultas y las frases. Revisa el texto antes de investigar.","Applying replaces queries and phrases. Review the text before starting research.")}</p>
              <button type="button" className="btn" onClick={e=>applyPlan(e.currentTarget.form)}>{t("Usar propuesta","Apply suggestions")}</button>
            </div>}
          </details>
          <div className="ss-actions">{Object.entries({web:"Web", news:t("Noticias","News"), papers:t("Estudios","Papers"), code:t("Código","Code"),images:t("Imágenes","Images"),videos:t("Vídeos","Videos")}).map(([value,label])=>
            <label key={value} className="ss-check"><input type="checkbox" name="channel" value={value}
              defaultChecked={(channels?.length?channels:["web"]).includes(value)}/>{label}</label>)}</div>
          <div className="ss-pair">
            <label>{t("Fuentes que mostrar","Sources to display")}<input className="field" type="number" name="limit" min="1" max="5" defaultValue="4" required/></label>
            <label>{t("Páginas que comprobar","Pages to check")}<input className="field" type="number" name="read_budget" min="1" max="12" defaultValue="8" required/></label>
          </div>
          <IndexField t={t}/>
          <label>{t("Dominios preferentes del canal web (hasta 2)","Preferred web domains (up to 2)")}<input className="field" name="preferred_domains" maxLength={404} placeholder="example.org, example.com"/>
            <small className="block help">{t("Se mantienen las demás fuentes permitidas. Las sugerencias del modelo requieren revisión.","Other permitted sources remain eligible. Review model suggestions.")}</small>
          </label>
          <label>{t("Lecturas prioritarias entre esos dominios","Priority reads across these domains")}
            <select className="field" name="preferred_reads" defaultValue="0">
              <option value="0">{t("Orden habitual","Default order")}</option>
              <option value="2">{t("Hasta dos páginas","Up to two pages")}</option>
              <option value="3">{t("Hasta tres páginas","Up to three pages")}</option>
            </select>
          </label>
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
        {!space&&!research&&<label>{t("Identificador de sección HTML (opcional)","HTML section ID (optional)")}
          <input className="field" name="section_id" maxLength={512} placeholder="id"/>
          <small className="block help">{t("Para una sola página, escribe el identificador que sigue a #. Solo se lee el texto HTML estático.","For one page enter the identifier after #. Only static HTML text is read.")}</small>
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
        {research && <label>{t("Referencias públicas para leer primero (opcional)","Public references to read first (optional)")}
          <textarea className="field" rows={2} name="seed_urls" maxLength={7504}
            placeholder={t("Una URL HTTPS por línea. Cuentan para el límite de fuentes.","One HTTPS URL per line. Counts toward the source limit.")}/>
        </label>}
        {research && <label>{t("Frases para localizar en el texto (opcional)","Phrases to find in the text (optional)")}
          <textarea className="field" rows={2} name="passage_queries" maxLength={542}
            placeholder={t("Hasta tres, una por línea. Solo para elegir citas en las fuentes leídas.","Up to three, one per line. Only used to select passages in the readings.")}/>
        </label>}
        {research&&!carry.length&&<label className="ss-check">
          <input type="checkbox" name="auto_answer"/>
          <span>{t("Responder al terminar la lectura","Answer after reading")}
            <small className="block help">{t("El modelo del Hub recibe la pregunta del plan y hasta ocho pasajes con 240 caracteres de contexto por lado. Solo se publican las consultas de búsqueda.","The Hub model receives the planning question and up to eight passages with 240 characters of surrounding text on each side. Only the search queries go to public search.")}</small>
          </span>
        </label>}
        <button className="btn btn-primary" disabled={!research&&(!count||count>5)}>{busy?t("Leyendo…","Reading…"):research?t("Investigar","Research"):t("Leer selección","Read selection")+" · "+count}</button>
      </fieldset>
    </form>
    <ErrorBox error={error}/>
    {results && <section aria-live="polite" className="space-y-3">
      <p>{results.read_count} / {results.rows.length} {t("fuentes leídas","sources read")} · {results.omitted} {t("pasajes omitidos","omitted passages")}</p>
      {research && <>
        {results.search_queries && <p className="break-words">{t("Búsqueda pública","Public search")} · {results.search_queries.join(" / ")}</p>}
        {results.priority&&<p>{t("Lecturas prioritarias","Priority reads")} · {results.priority.attempted} / {results.priority.requested} · {t("Resultados conservados","Retained results")} {results.priority.retained}</p>}
        {results.references?.map(ref=><div key={ref.seed_index}>
          <ExtLink href={ref.url}>{t("Referencia aportada ","Supplied reference ")+ref.seed_index} ↗</ExtLink>
          {" · "}{states[ref.state]||ref.state} · {ref.key?t("Fuente ","Source ")+ref.key:t("Fuera de la selección","Outside selection")}
        </div>)}
        <p>{results.attempted} {t("intentos","attempts")} · {results.skipped} {t("fuentes omitidas","skipped sources")} · {results.provider_issues} {t("errores de proveedor","provider errors")}</p>
      </>}
      {results.citation_ranks && <ol>{results.queries.map((q,i)=><li key={i}>{q} · {results.citation_ranks[i].length?t("Citas en fuentes ","Citations in sources ")+results.citation_ranks[i].join(", "):t("Sin cita completa","No full citation")}</li>)}</ol>}
      {results.read_count>0&&<Recall results={results} extras={extras} add={add} t={t}/>}
      {results.answer?.status==="no_passages"&&<p>{t("No hay pasajes para responder.","No passages available for an answer.")}</p>}
      {results.answer?.status==="pending"&&<p>{t("Síntesis pendiente. Puedes volver a intentarlo con los pasajes de esta lectura.","Answer pending. Retry using the passages from this reading.")} · {results.answer.code} {results.answer.retry_after_s&&results.answer.retry_after_s+" s"}</p>}
      <Synthesis results={results} extras={extras} add={add} t={t} continueWith={research?continueWith:null}/>
      {results.rows.map((row,i)=><article className="panel space-y-2" key={row.key}>
        <strong>{(research?row.key:i+1)+" · "}{row.title||row.url}</strong> {row.section_id&&<span className="break-all">#{row.section_id} </span>}<ExtLink href={row.section_url||row.url}>{t("Fuente","Source")} ↗</ExtLink>
        {row.via&&<p>{t("Enlace de la fuente ","Link from source ")}{row.via.parent_rank} · {t("consulta ","query ")}{row.via.query_index} · {row.via.anchor}</p>}
        {row.seed_index&&<p>{t("Referencia aportada ","Supplied reference ")+row.seed_index}</p>}
        {row.preferred_pick&&<p>{t("Lectura prioritaria","Priority read")} · {row.preferred_pick}</p>}
        {row.preferred_domain&&<p>{t("Destino en dominio preferente","Final host in preferred domain")} · {row.preferred_domain}</p>}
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
          <Citation key={row.snapshot+"-"+x.start} extras={extras} add={add} row={row} passage={x} filters={results.filters} t={t}/>
        </div>)}
        {row.state==="readable" && row.snapshot && row.text_sha256 &&
          <FindInReading row={row} filters={results.filters} extras={extras} add={add} t={t}/>}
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

function SelectExcerpt({detail,row,filters,extras,add,t}){
  const box=React.useRef(null);
  const [picked,pick]=useState(null), [busy,wait]=useState(false), [error,warn]=useState(null);
  React.useEffect(()=>{
    function selected(){
      const selection=window.getSelection();
      if(!selection?.rangeCount||selection.isCollapsed||!box.current) return;
      const r=selection.getRangeAt(0);
      if(!box.current.contains(r.startContainer)||!box.current.contains(r.endContainer)) return;
      const before=r.cloneRange();
      before.selectNodeContents(box.current);
      before.setEnd(r.startContainer,r.startOffset);
      const text=r.toString();
      const start=detail.start-Array.from(detail.before).length+Array.from(before.toString()).length;
      pick(text.trim()?{snapshot:detail.snapshot,text,start,end:start+Array.from(text).length}:null);
      warn(null);
    }
    document.addEventListener("selectionchange",selected);
    return ()=>document.removeEventListener("selectionchange",selected);
  },[detail]);
  const included=picked&&(extras.some(x=>samePassage(x,picked))||
    row.passages.some(x=>x.start===picked.start && x.end===picked.end));
  async function check(){
    wait(true);warn(null);
    try {
      const result=await api.call("web_citation",{...filters,url:detail.url,snapshot:detail.snapshot,
        text_sha256:detail.text_sha256,start:detail.start,end:detail.end,text:detail.text,
        context_chars:2000,excerpt:picked.text,excerpt_start:picked.start});
      if(!result.selection||!samePassage(result.selection,picked)||result.selection.text!==picked.text)
        throw new Error(t("No se pudo cotejar la selección.","Could not verify the selection."));
      add(old=>old.length>=12||old.some(x=>samePassage(x,picked))?old:[...old,result.selection]);
    } catch(e){warn(e);} finally {wait(false);}
  }
  return <>
    <p className="help">{t("Selecciona texto del contexto para añadir una cita de hasta 1500 caracteres.","Select text in the context to add a quote of up to 1,500 characters.")}</p>
    {detail.jump_url&&<ExtLink href={detail.jump_url}>{t("Buscar la cita en el original","Find quote in original")} ↗</ExtLink>}
    <blockquote ref={box} style={{whiteSpace:"pre-wrap",overflowWrap:"anywhere"}}>{detail.before}<mark>{detail.text}</mark>{detail.after}</blockquote>
    {picked&&<div className="space-y-1">
      <small style={{overflowWrap:"anywhere"}}>[{picked.start}, {picked.end}) · {Array.from(picked.text).slice(0,90).join("")}</small>
      <button type="button" className="btn" onClick={check} disabled={busy||included||extras.length>=12||picked.end-picked.start>1500}>
        {included?t("En la lista de síntesis","In synthesis list"):picked.end-picked.start>1500?t("Acorta la selección","Shorten selection"):
          extras.length>=12?t("Límite de 12 adicionales","12 additional passages reached"):t("Cotejar y añadir selección","Check and add selection")}
      </button>
    </div>}
    <ErrorBox error={error}/>
  </>;
}

function Citation({row, passage, filters, extras, add, t}){
  const [detail,show]=useState(null), [busy,wait]=useState(false), [error,warn]=useState(null);
  async function check(image=false){
    wait(true);warn(null);
    try {
      const result=await api.call(image?"web_citation_page":"web_citation", {
        ...filters,url:row.url,snapshot:row.snapshot,text_sha256:row.text_sha256,
        start:passage.start,end:passage.end,text:passage.text,context_chars:2000
      });
      show(result);
    } catch(e){warn(e);} finally {wait(false);}
  }
  return <div className="space-y-1">
    <button type="button" className="btn" disabled={busy} onClick={detail?()=>show(null):()=>check()}>
      {busy?t("Comprobando…","Checking…"):detail?t("Ocultar contexto","Hide context"):t("Cotejar cita y ver contexto","Check quote and show context")}
    </button>
    <ErrorBox error={error}/>
    {detail?.verified&&<div aria-live="polite">
      <small>{t("La cita coincide con la lectura original.","The quotation matches the original reading.")}
        {detail.page&&" · "+t("Página ","Page ")+detail.page}</small>
      <SelectExcerpt detail={detail} row={row} filters={filters} extras={extras} add={add} t={t}/>
      {detail.document_format==="pdf" && !detail.image && <button type="button" className="btn" disabled={busy} onClick={()=>check(true)}>
        {t("Volver a descargar y cotejar página del PDF","Download again and check PDF page")}
      </button>}
      {detail.image&&<div className="overflow-auto" style={{maxHeight:"75vh"}}>
        <img src={"data:image/jpeg;base64,"+detail.image} style={{width:detail.width,maxWidth:"none"}} alt={t("Página del PDF ","PDF page ")+detail.page}/>
      </div>}
    </div>}
  </div>;
}

function Comparison({report,results,extras,add,t}){
  return <section aria-live="polite" className="space-y-2">
    <strong>{report.checked} {t("pasajes cotejados","passages checked")} · {report.cited} {t("celdas con cita","cited cells")} · {report.missing} {t("sin cita","uncited")}</strong>
    <p>{t("Revisa si cada cita responde al criterio. Una celda vacía solo indica que no se seleccionó una cita verificable.","Check whether each quote addresses the criterion. A gap means no verifiable quote was selected.")}</p>
    {report.discarded>0&&<small>{t("Propuestas descartadas","Discarded suggestions")} · {report.discarded}</small>}
    {report.comparisons.map(item=><section key={item.criterion} className="space-y-2">
      <h4 className="font-semibold">{item.criterion}</h4>
      <div style={{display:"grid",gap:"0.75rem",gridTemplateColumns:"repeat(auto-fit,minmax(min(100%,16rem),1fr))"}}>
        {report.documents.map((doc,i)=>{
          const q=item.cells[i], row=results.rows.find(x=>x.snapshot===doc.snapshot);
          return <article className="panel space-y-2 min-w-0" key={doc.snapshot}>
            <ExtLink href={doc.final_url} className="block underline font-semibold">{doc.number} · {row?.title||new URL(doc.final_url).hostname} ↗</ExtLink>
            {q?<><blockquote>{q.text}</blockquote>
              <small>{q.page&&t("Página ","Page ")+q.page+" · "}[{q.start}, {q.end})</small>
              <Citation key={q.snapshot+"-"+q.start+"-"+q.end} extras={extras} add={add} row={row||{...q,passages:[]}} passage={q} filters={results.filters} t={t}/>
            </>:<p className="help">{t("Sin cita seleccionada","No quote selected")}</p>}
          </article>;
        })}
      </div>
    </section>)}
  </section>;
}

function Synthesis({results,extras,add,t,continueWith}){
  const [draft,suggest]=useState(null);
  const [matrix,compare]=useState(false);
  const [report,set]=useState(results.answer?.findings?results.answer:null), [busy,wait]=useState(false), [error,warn]=useState(null);
  const items=[];
  for(const row of results.rows){
    for(const passage of row.passages) {
      if(items.some(x=>x.snapshot===row.snapshot && x.start===passage.start && x.end===passage.end)) continue;
      items.push({url:row.url,snapshot:row.snapshot,text_sha256:row.text_sha256,
        start:passage.start,end:passage.end,text:passage.text});
    }
  }
  for(const passage of extras) {
    if(!items.some(x=>samePassage(x,passage))) items.push(passage);
  }
  if(!items.length) return null;
  const labels={observation:t("Observación","Observation"),agreement:t("Coincidencia","Agreement"),
    conflict:t("Posible contradicción","Possible conflict"),different_context:t("Contextos distintos","Different contexts")};
  async function submit(event){
    event.preventDefault();
    const form=new FormData(event.currentTarget);
    const criteria=form.get("criteria").split("\n").map(x=>x.trim()).filter(Boolean);
    const passages=form.getAll("passage").map(i=>items[Number(i)]);
    const parts=partsOf(form.get("parts"));
    const pending=event.nativeEvent.submitter?.name==="pending";
    const follow=continueWith&&(pending||event.nativeEvent.submitter?.name==="follow");
    suggest(null);
    set(null);warn(null);
    if(!passages.length || passages.length>12){
      warn(new Error(t("Selecciona de 1 a 12 pasajes.","Select 1 to 12 passages.")));
      return;
    }
    wait(true);
    try {
      if(follow){
        const remaining=pending?report.pending_parts:parts;
        const question=pending?remaining.join("\n"):form.get("question");
        const result=await api.call("web_research_plan",{...results.filters,question,
          passages,previous_queries:results.search_queries||results.queries});
        suggest({...result,passages,parts:remaining});
        return;
      }
      set(await api.call("web_synthesis",{...results.filters,report_language:t("es","en"),question:form.get("question"),passages,...(criteria.length?{criteria}:parts.length?{answer_parts:parts}:{numbered:form.has("numbered")})}));
    } catch(e){warn(e);} finally {wait(false);}
  }
  return <details className="panel space-y-2" open={!!results.answer}>
    <summary className="cursor-pointer font-semibold">{t("Sintetizar y contrastar citas","Synthesize and compare quotes")}</summary>
    <p>{t("Se cotejan los pasajes con sus capturas. El modelo del Hub recibe la pregunta, los criterios y el texto seleccionado.","The excerpts are checked against snapshots. The Hub model receives your question, criteria and selected text.")}</p>
    <form onSubmit={submit} onChange={()=>{set(null);warn(null);suggest(null)}}>
      <fieldset disabled={busy} className="space-y-2">
        <label>{t("Pregunta","Question")}<textarea className="field" rows={2} name="question" minLength={2} maxLength={600} required defaultValue={results.question||(results.search_queries||results.queries).join(" · ")}/></label>
        <label>{t("Criterios de comparación opcionales","Optional comparison criteria")}
          <textarea className="field" rows={2} name="criteria" maxLength={420} onChange={event=>compare(!!event.target.value.trim())} placeholder={t("Un criterio por línea","One per line")}/>
          <small className="block help">{t("Para ver citas por criterio, usa de 1 a 4 criterios y de 2 a 5 capturas, hasta 12 celdas. Déjalo vacío para una síntesis.","Use 1–4 criteria and 2–5 snapshots for up to 12 cells. Leave blank for a synthesis.")}</small>
        </label>
        {!matrix&&<Parts name="parts" t={t} initial={results.parts}/>}
        {!matrix&&<label className="ss-check">
          <input type="checkbox" name="numbered" defaultChecked={!!results.answer}/>
          <span>{t("Elegir citas numeradas","Select numbered quotes")}
            <small className="block help">{t("El modelo elige números. Hermes conserva el texto y su posición, incluidas fechas alemanas y abreviaturas de mes y versión.","The model selects numbers. Hermes preserves text and positions, including German dates and common month and version abbreviations.")}</small>
          </span>
        </label>}
        {items.map((item,i)=><label className="ss-check" key={i}>
          <input type="checkbox" name="passage" value={i} defaultChecked={results.answer_selection?results.answer_selection.some(s=>s.start===item.start&&s.end===item.end&&results.rows.some(row=>row.key===s.key&&row.snapshot===item.snapshot)):i<12}/>
          <span>{extras.includes(item)&&t("Añadido · ","Added · ")}{i+1} · {new URL(item.url).hostname} · [{item.start}, {item.end})<small className="block help">{Array.from(item.text).slice(0,94).join("")}</small></span>
        </label>)}
        <button className="btn">{busy?t("Contrastando…","Comparing…"):t("Generar síntesis","Generate synthesis")}</button>
        {continueWith&&<>
          <p className="help">{t("Para investigar lo que falta, usa la pregunta y los pasajes elegidos. El modelo recibe también las consultas anteriores. Los criterios solo se usan para la comparación.","To plan a follow-up, use the question and selected passages. The model also sees the previous queries. Criteria apply only to comparisons.")}</p>
          {report?.pending_parts?.length>0&&<button className="btn" name="pending">{t("Planificar solo los apartados pendientes","Plan only the open questions")}</button>}
          <button className="btn" name="follow">{t("Proponer otra ronda","Suggest a follow-up")}</button>
        </>}
      </fieldset>
    </form>
    <ErrorBox error={error}/>
    {draft&&<section aria-live="polite" className="space-y-2">
      {draft.leads.map(item=><article key={item.query} className="panel space-y-1">
        <strong>{item.query}</strong><p>{item.reason}</p>
        <ExtLink href={item.citation.url}>{new URL(item.citation.url).hostname} ↗</ExtLink>
        <blockquote>{item.citation.text}</blockquote>
        <small>[{item.citation.start}, {item.citation.end})</small>
        {item.phrase&&<p>{t("Frase local","Local phrase")} · {item.phrase}</p>}
      </article>)}
      {draft.leads.length?<><p>{t("Revisa las consultas públicas. Se sustituyen la pregunta, las búsquedas y las frases locales. Conservas los pasajes seleccionados para la siguiente síntesis.","Review public queries. The question, searches and local phrases will be replaced. Selected passages carry over to the next synthesis.")}</p>
        <button type="button" className="btn" onClick={()=>continueWith(draft)}>{t("Editar nueva ronda","Edit follow-up")}</button>
      </>:<p>{t("Sin propuestas con cita verificable.","No suggestions with verified quotations.")}</p>}
    </section>}
    {report?.report_files?.length>0&&<div className="flex flex-wrap gap-2">
      {report.report_files.map(file=><button type="button" className="btn" key={file.name} onClick={()=>{
        const blob=new Blob([Uint8Array.from(atob(file.data),x=>x.charCodeAt(0))],{type:file.mime});
        const link=document.createElement("a");
        link.href=URL.createObjectURL(blob);
        link.download=file.name;
        link.click();
        setTimeout(()=>URL.revokeObjectURL(link.href),30000);
      }}>{t("Descargar ","Download ")+(file.name.endsWith(".docx")?"Word":"Markdown")}</button>)}
    </div>}
    {report?.comparisons&&<Comparison {...{report,results,extras,add,t}}/>}
    {report?.pending_parts?.length>0&&<section aria-live="polite">
      <strong>{t("Apartados pendientes","Open questions")}</strong>
      <ul>{report.pending_parts.map(q=><li key={q}>{q}</li>)}</ul>
    </section>}
    {report?.findings&&<section aria-live="polite" className="space-y-2">
      <strong>{report.checked} {t("pasajes cotejados","passages checked")} · {report.discarded} {t("conclusiones descartadas","discarded findings")}</strong>
      <p>{t("Revisa la interpretación del modelo y si las fuentes son independientes. Solo se ha cotejado el texto citado.","Review the model interpretation and source independence. Only the quoted text has been checked.")}</p>
      {!report.findings.length&&<p>{t("Sin conclusiones con citas suficientes.","No findings with sufficient citations.")}</p>}
      {report.findings.map((item,i)=><article key={i} className="panel space-y-2">
        {item.part&&<><strong>{item.part_index}. {item.part}</strong><p>{t("Dato citado","Quoted value")} · {item.value}</p></>}
        <b>{item.kind==="observation"?labels.observation:labels[item.kind]+" · "+item.host_count+" "+t("sitios","sites")}</b>
        <p>{item.claim}</p>
        {item.citations.map((q,j)=><div key={j} className="space-y-1">
          <ExtLink href={q.final_url}>{new URL(q.final_url).hostname} ↗</ExtLink>
          {q.jump_url&&<ExtLink href={q.jump_url}>{t("Buscar la cita en el original","Find quote in original")} ↗</ExtLink>}
          <blockquote>{q.text}</blockquote>
          <small>{q.quote_id&&t("Cita ","Quote ")+q.quote_id+" · "}{q.page&&t("Página ","Page ")+q.page+" · "}[{q.start}, {q.end})</small>
          <Citation key={q.snapshot+"-"+q.start+"-"+q.end} extras={extras} add={add} row={results.rows.find(row=>row.snapshot===q.snapshot)||{...q,passages:[]}} passage={q} filters={results.filters} t={t}/>
        </div>)}
      </article>)}
    </section>}
  </details>;
}

function samePassage(x,y){
  return x.snapshot===y.snapshot && x.start===y.start && x.end===y.end;
}

function PairedText({span}){
  if(!span.nearby) return span.text;
  const {start,end,near_start,near_end}=span.nearby;
  const [a,b,c,d]=(start<near_start?[start,end,near_start,near_end]:[near_start,near_end,start,end]).map(i=>i-span.start);
  const chars=Array.from(span.text);
  const cut=(i,j)=>chars.slice(i,j).join("");
  return <>{cut(0,a)}<mark>{cut(a,b)}</mark>{cut(b,c)}<mark>{cut(c,d)}</mark>{cut(d)}</>;
}

function Recall({results,extras,add,t}){
  const [near,editNear]=useState("");
  const [literal,match]=useState(false);
  const [detail,show]=useState(null), [busy,wait]=useState(false), [error,warn]=useState(null);
  const readings=[];
  for(const {url,state,snapshot,text_sha256} of results.rows){
    if(state==="readable" && snapshot && text_sha256 && !readings.some(x=>x.snapshot===snapshot))
      readings.push({url,snapshot,text_sha256});
  }
  async function submit(e){
    e.preventDefault();
    const form=new FormData(e.currentTarget);
    const queries=form.get("recall_phrases").split("\n").map(q=>q.trim()).filter(Boolean);
    wait(true);show(null);warn(null);
    try {
      if(!queries.length||queries.length>3||queries.some(q=>Array.from(q).length>180))
        throw new Error(t("Escribe de una a tres frases de hasta 180 caracteres.","Enter one to three phrases of up to 180 characters."));
      show(await api.call("web_recall",{...results.filters,...results.readingOptions,readings,queries,exact:literal,...(literal&&near.trim()?{near:near.trim()}:{}),passages_per_query:literal?Number(form.get("sample")):1}));
    } catch(e){warn(e);} finally {wait(false);}
  }
  return <details className="space-y-2">
    <summary className="cursor-pointer font-semibold">{t("Buscar en estas capturas","Search these snapshots")} · {readings.length}</summary>
    <form onSubmit={submit} onChange={()=>{show(null);warn(null);}}>
      <fieldset disabled={busy} className="space-y-2">
        <label>{t("Hasta tres frases, una por línea. Sin volver a consultar la web.","Up to three phrases, one per line. No new web search.")}
          <textarea className="field" rows={3} name="recall_phrases" required/></label>
        <label className="block"><input type="checkbox" name="literal" checked={literal} onChange={e=>match(e.target.checked)}/> {t("Frases exactas","Exact phrases")}</label>
        {literal&&<label>{t("Junto a esta frase (opcional)","Near this phrase (optional)")}
          <input className="field" name="near" maxLength={240} value={near} onChange={e=>editNear(e.target.value)}/>
          <small className="block help">{t("En cualquier orden, en los mismos 480 caracteres.","In either order, within the same 480 characters.")}</small>
        </label>}
        {literal&&<label>{t("Pasajes por frase y documento","Passages per phrase and document")}
          <select className="field" name="sample">
            {[1,2,3,4,5].map(n=><option key={n} value={n}>{n===1?(near.trim()?t("Pareja más cercana","Closest pair"):t("Primera coincidencia","First match")):t("Hasta ","Up to ")+n}</option>)}
          </select>
        </label>}
        <button className="btn">{busy?t("Buscando…","Searching…"):t("Revisar capturas","Check snapshots")}</button>
      </fieldset>
    </form>
    <ErrorBox error={error}/>
    {detail&&<div aria-live="polite" className="space-y-2">
      {detail.queries.map((q,i)=><p key={i}>{q} · {detail.citation_ranks[i].length} {t("fuentes con cita completa","sources with full match")}</p>)}
      {detail.rows.map(row=><article className="panel space-y-2" key={row.key}>
        <strong className="break-words">{row.title||row.url}</strong> <ExtLink href={row.url}>{t("Fuente","Source")} ↗</ExtLink>
        {row.state!=="readable"&&<p>{t("Captura no disponible","Snapshot unavailable")} · {row.state}</p>}
        {row.source_truncated&&<p>{t("Lectura parcial","Partial reading")}</p>}
        {row.passages.map((x,i)=>{
          const passage={url:row.url,snapshot:row.snapshot,text_sha256:row.text_sha256,start:x.start,end:x.end,text:x.text};
          const included=extras.some(y=>samePassage(y,passage)) || results.rows.some(y=>y.snapshot===row.snapshot && y.passages.some(z=>z.start===x.start&&z.end===x.end));
          return <div key={i}>
            <b>{detail.queries[x.query_index-1]}</b>
            {x.occurrence_index&&<small> · {t("Aparición ","Occurrence ")+x.occurrence_index+t(" de "," of ")+x.occurrence_total}</small>}
            {x.match==="partial"&&<small> · {t("Coincidencia parcial","Partial match")}</small>}
            {x.nearby&&<small> · {t("Caracteres entre frases","Characters between phrases")} · {x.nearby.gap}</small>}
            <blockquote><PairedText span={x}/></blockquote>
            <small>{x.page&&t("Página ","Page ")+x.page+" · "}{x.time_range&&x.time_range.start_ms+" – "+x.time_range.end_ms+" ms · "}[{x.start}, {x.end})</small>
            <Citation row={row} passage={x} filters={results.filters} extras={extras} add={add} t={t}/>
            <button type="button" className="btn" disabled={included||extras.length>=12} onClick={()=>add(old=>[...old,passage])}>
              {included?t("En la lista de síntesis","In synthesis list"):extras.length>=12?t("Límite de 12 adicionales","12 additional passages reached"):t("Añadir a la síntesis","Add to synthesis")}
            </button>
          </div>;
        })}
      </article>)}
    </div>}
  </details>
}

function FindInReading({row,filters,extras,add,t}){
  const [detail,show]=useState(null), [busy,wait]=useState(false), [error,warn]=useState(null);
  const passage=detail?.passage;
  const included=passage&&(extras.some(x=>samePassage(x,passage)) ||
    row.passages.some(x=>x.start===passage.start && x.end===passage.end));
  const chars=Array.from(passage?.text||"");
  const start=passage?detail.match_start-passage.start:0, end=passage?detail.match_end-passage.start:0;
  async function submit(e){
    e.preventDefault();
    const form=new FormData(e.currentTarget);
    wait(true);show(null);warn(null);
    try {
      show(await api.call("web_occurrence",{...filters,url:row.url,snapshot:row.snapshot,text_sha256:row.text_sha256,
        query:form.get("phrase"),occurrence:Number(form.get("ordinal"))}));
    } catch(e){warn(e);} finally {wait(false);}
  }
  return <details className="space-y-2">
    <summary className="cursor-pointer font-semibold">{t("Buscar en la captura","Find in snapshot")}</summary>
    <form onSubmit={submit} onChange={()=>{show(null);warn(null);}}>
      <fieldset disabled={busy} className="flex flex-wrap gap-2 items-end">
        <label className="flex-1 min-w-[145px]">{t("Frase exacta","Exact phrase")}<input className="field" name="phrase" maxLength={480} required/></label>
        <label>{t("Aparición","Occurrence")}<input className="field" name="ordinal" type="number" min={1} max={600000} defaultValue={1} required/></label>
        <button className="btn">{busy?t("Cotejando…","Checking…"):t("Localizar","Locate")}</button>
      </fieldset>
    </form>
    <ErrorBox error={error}/>
    {detail&&<p role="status">{t("Coincidencias en el texto leído","Matches in captured text")} · {detail.total}
      {detail.state==="outside"&&t(" · Elige un número menor."," · Choose a smaller number.")}
      {detail.source_truncated&&t(" · Lectura parcial"," · Partial reading")}</p>}
    {passage&&<>
      <blockquote style={{overflowWrap:"anywhere"}}>{chars.slice(0,start).join("")}<mark>{chars.slice(start,end).join("")}</mark>{chars.slice(end).join("")}</blockquote>
      <small className="block help">{detail.page&&t("Página ","Page ")+detail.page+" · "}
        {detail.time_range&&detail.time_range.start_ms+" – "+detail.time_range.end_ms+" ms · "}
        [{detail.match_start}, {detail.match_end})</small>
      <button className="btn" type="button" disabled={included||extras.length>=12} onClick={()=>add(old=>[...old,passage])}>
        {included?t("En la lista de síntesis","In synthesis list"):extras.length>=12?t("Límite de 12 adicionales","12 additional passages reached"):t("Añadir a la síntesis","Add to synthesis")}
      </button>
    </>}
  </details>
}
