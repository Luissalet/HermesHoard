import { Channels, Provenance } from "./Channels.jsx";
import { Evidence } from "./Evidence.jsx";
import React, { useEffect, useRef, useState } from "react";
import { api } from "../api.js";
import { useApp } from "../context.js";
import { useLoad, Field, ErrorBox, ExtLink, Icon } from "../components/ui.jsx";
import { money, clock } from "../format.js";
import "./Spaces.css";

const size = 18;
const link = id => "#/spaces/" + id;
const heart = "M12 21S2 15 2 8.5a5.5 5.5 0 0110-3.1A5.5 5.5 0 0122 8.5C22 15 12 21 12 21Z";
const compass = "M22 12a10 10 0 11-20 0 10 10 0 0120 0ZM16 8l-3 5-5 3 3-5z";
function words(lang) {
  const t = (es,en) => lang === "es" ? es : en;
  return { t, cash:n => n == null ? t("Importe pendiente","Cost unknown") : money(n,"EUR",lang), when:v => clock(v,lang) };
}

function Picture({ row }) {
  const [index, next] = useState(0);
  const src = [row.image, ...(row.alternates || [])][index];
  return src ? <img loading="lazy" referrerPolicy="no-referrer" alt="" src={src} onError={() => next(index + 1)} /> :
    <Icon d={compass} size={36} />;
}

function Form({ mode, space, entry, close, saved }) {
  const { t } = words(useApp().lang);
  const ref = useRef(null);
  const isEntry = mode === "entry";
  const [kind, setKind] = useState(space?.kind || "catalog");
  const [busy, setBusy] = useState(false);
  const [error, fail] = useState(null);
  useEffect(() => { const dialog = ref.current; dialog.showModal(); return () => dialog.close(); }, []);
  const initial = isEntry ? entry : space;
  function field(key, label, type="text", maxLength=100, required=false) {
    return <Field label={label}><input className="field" name={key} type={type} maxLength={maxLength} required={required}
      min={type === "number" ? (["minutes","price"].includes(key) && isEntry ? 0 : key === "minutes" ? 1 : 0.01) : undefined}
      max={key === "minutes" ? 1440 : undefined} step={type === "number" ? (key === "minutes" ? 1 : "0.01") : undefined}
      readOnly={!!initial && ["query", "url"].includes(key)} defaultValue={initial?.[key] ?? ""} /></Field>;
  }
  async function submit(e) {
    e.preventDefault();
    const values = Object.fromEntries(new FormData(e.target));
    for (const key of ["price","max_price","minutes"]) if (key in values) values[key] = values[key] === "" ? null : Number(values[key]);
    if (space) values.space_id = space.space_id;
    if (isEntry) values.verified = !!values.verified;
    else values.daily = !!values.daily;
    fail(null); setBusy(true);
    try {
      const result = await api.call(isEntry ? "search_space_entry" : "search_space_save", values);
      saved(result.space_id);
    } catch (err) { fail(err); setBusy(false); }
  }
  return <dialog className="ss-dialog" ref={ref} onCancel={close}>
    <form className="space-y-3" onSubmit={submit}>
      <div className="ss-bar"><h2>{isEntry ? t("Ficha de la pista","Lead details") : space ? t("Configurar búsqueda","Search settings") : t("Nueva búsqueda","New search")}</h2>
        <button type="button" className="btn" onClick={close}>×</button></div>
      {isEntry ? <>
        {field("title", t("Título","Title"),"text",160,true)}
        {field("url",t("Enlace a la fuente","Source link"),"url",1500,true)}
        {field("location",t("Localidad","Town"),"text",120)}
        <div className="ss-pair">
          {field("price",t("Importe total (€)","Total cost (€)"),"number")}
          {field("minutes",t("Trayecto de ida (min)","One-way trip (min)"),"number")}
        </div>
        <Field label={t("Prioridad","Priority")}><select className="field" name="preference" defaultValue={entry?.preference || "normal"}>
          <option value="preferred">{t("Preferente","Preferred")}</option><option value="normal">Normal</option>
          <option value="last">{t("Último recurso","Last resort")}</option></select></Field>
        <label className="ss-check"><input name="verified" type="checkbox" defaultChecked={entry?.verified} />
          {t("He comprobado el origen, los requisitos y la disponibilidad.", "I checked the source, criteria and availability.")}</label>
        <p className="help">{t("Deja en blanco los datos desconocidos. Un cero significa gratis o sin desplazamiento.", "Leave unknown values blank. Zero means free or no travel.")}</p>
      </> : <>
        {field("name",t("Nombre de la tarjeta","Card name"),"text",80,true)}
        <Field label={t("Buscar en","Search in")}><select className="field" value={kind} disabled={!!space} onChange={e => setKind(e.target.value)}>
          <option value="catalog">{t("Catálogo de Hermes","Hermes catalog")}</option>
          <option value="web">{t("Web y anuncios externos","Web and listings")}</option>
        </select></Field><input type="hidden" name="kind" value={kind} />
        {field("query",t("Palabras obligatorias","Required keywords"),"text",200,true)}
        {kind === "web" && field("context",t("Otros términos públicos de búsqueda","Extra public search terms"),"text",160)}
        {field("exclude",t("Excluir frases separadas por comas","Exclude comma-separated phrases"),"text",200)}
        {field("max_price",t("Presupuesto máximo (€)","Budget cap (€)"),"number")}
        {kind === "web" && <>
          <div className="ss-pair">{field("origin",t("Origen","From"))}{field("minutes",t("Máximo de ida (min)","Max one way (min)"),"number")}</div>
          <label className="ss-check"><input type="checkbox" name="daily" defaultChecked={space?.daily} />
            {t("Consultar a diario en buscadores externos. Solo se envían las palabras obligatorias y los términos públicos.", "Search the web daily. Only keywords and extra public terms are sent.")}</label>
        </>}
      </>}
      <Field label={t("Notas y criterios privados","Private notes and criteria")}><textarea rows={3} className="field" name="notes" maxLength={600} defaultValue={initial?.notes || ""}/></Field>
      <ErrorBox error={error} />
      <button className="btn btn-primary" type="submit" disabled={busy}>{t("Guardar","Save")}</button>
    </form>
  </dialog>;
}

function Preview({ card, restore }) {
  const {t,cash} = words(useApp().lang);
  const catalog = card.kind === "catalog";
  const c = card.counts;
  const body = <>
    <div className={"ss-art " + (catalog ? "ss-shop" : "ss-web")}>
      {catalog && card.previews.length ? card.previews.map((p,i) => <Picture key={i} row={p}/>) :
        <><Icon d={compass} size={56} /><span>{card.query}</span></>}
    </div>
    <div className="ss-body">
      <small>{catalog ? t("Catálogo", "Catalog") : t("Web y anuncios","Web and listings")}{card.max_price && " · ≤ " + cash(card.max_price)}</small>
      <h2>{card.name}</h2>
      <p>{[card.origin, card.minutes && "≤ " + card.minutes + " min", card.previews[0]?.title].filter(Boolean).join(" · ") || card.query}</p>
      <div className="ss-stats"><span>{c.all} {c.all===1 ? t("resultado","result") : t("resultados","results")}</span>
        <span>{catalog ? c.deals + (c.deals===1 ? t(" oferta"," deal") : t(" ofertas"," deals")) : c.pending + t(" por revisar"," to check")}</span>
        {!!c.inbox && <b>{c.inbox} {t("nuevos","new")}</b>}</div>
    </div>
  </>;
  return card.archived ? <article className="ss-tile">{body}<button className="btn" onClick={restore}>{t("Reabrir","Reopen")}</button></article> :
    <a className="ss-tile" href={link(card.space_id)}>{body}</a>;
}

function Result({ row, space, act, edit, busy }) {
  const { t, cash, when } = words(useApp().lang);
  const shop = space.kind === "catalog";
  let host;
  try { host = new URL(row.url).hostname; } catch { host = ""; }
  const route = space.origin && row.location ? "https://www.google.com/maps/dir/?" + new URLSearchParams({
    api:"1", origin:space.origin, destination:row.location, travelmode:"driving"
  }) : "";
  return <article className="ss-result">
    {shop && <div className="ss-photo"><Picture row={row}/></div>}
    <div className="ss-body">
      <div className="ss-bar"><small>{shop ? row.store : host || t("Enlace no válido","Invalid link")}</small>
        <button className="ss-star" aria-label={t("Favorito","Star")} aria-pressed={row.starred} disabled={busy}
          onClick={() => act(row.starred ? "unstar":"star", row.key)}><Icon d={heart} size={18}/></button>
      </div>
      <h3>{row.title}</h3>
      {row.discovery && <Provenance source={row.discovery} t={t}/>}
      <div className="ss-stats">
        {row.unread && <b>{t("Nuevo","New")}</b>}
        {!row.present ? <span>{t("Ya no coincide","No longer matches")}</span> : shop ? <>
          <span>{row.shops} {t("tiendas","shops")}</span>{row.lang && <span>{row.lang}</span>}
        </> : <>
          <b>{row.over ? t("Fuera de límites","Over limit") : row.qualified ? t("Comprobada","Verified") : t("Por comprobar","To check")}</b>
          {row.preference !== "normal" && <span>{row.preference === "preferred" ? t("Preferente","Preferred") : t("Último recurso","Last resort")}</span>}
        </>}
      </div>
      {row.present && <strong>{cash(row.price)} {row.was && <s>{cash(row.was)}</s>}</strong>}
      {row.present && shop && row.pvp > 0 && <small>{t("PVP","List")} {cash(row.pvp)} · {((row.price/row.pvp-1)*100).toFixed(1)} %</small>}
      {row.present && shop && row.next_price > row.price &&
        <small>{cash(row.next_price-row.price)} {t("menos que la siguiente tienda","below the next shop")}</small>}
      {!shop && <p>{[row.location, row.minutes != null ? row.minutes+" min" : space.minutes && t("Trayecto pendiente","Trip unknown")].filter(Boolean).join(" · ")}</p>}
      {row.notes && <p>{row.notes}</p>}
      <small>{when(row.checked || row.observed)}</small>
      <div className="ss-actions">
        {shop ? <a href={"#/compare?product_id=" + row.product_id + "&currency=EUR"}>{t("Comparar","Compare")} →</a> :
          <button className="btn-link" onClick={edit}>{t("Revisar ficha","Review details")}</button>}
        {host && <ExtLink href={row.url}>{t("Fuente","Source")} ↗</ExtLink>}
        {route && <ExtLink href={route}>{t("Ruta","Route")} ↗</ExtLink>}
        <button className="btn-link" disabled={busy} onClick={() => act(row.hidden ? "restore" : "hide",row.key)}>
          {row.hidden ? t("Recuperar","Restore") : t("Descartar","Dismiss")}</button>
      </div>
    </div>
  </article>;
}
export default function Spaces({param}) {
  const {lang,notify} = useApp();
  const {t,when,cash} = words(lang);
  const [dialog,show] = useState(null);
  const [busy,wait] = useState(false);
  const [revision,refresh] = useState(0);
  const [archived,archive] = useState(false);
  const [section,choose] = useState("all");
  const [offset,page] = useState(0);
  const [sort,order] = useState("priority");
  const [text,search] = useState("");
  const [term,filter] = useState("");
  const top = useRef(null);
  useEffect(() => { const timer=setTimeout(() => {filter(text);page(0);},280); return () => clearTimeout(timer); },[text]);
  const {data,error,loading} = useLoad(() => api.call("search_spaces", {space_id:param || "",section,offset,limit:size,sort,text:term,archived}),
    [param,section,offset,sort,term,archived,revision]);
  const s = data?.space;
  const shop = s?.kind === "catalog";
  const tabs = {all:t("Todos","All"), ...(shop ? {deals:t("Ofertas","Deals")} :
    {qualified:t("Comprobadas","Verified"),pending:t("Por revisar","To check")}), starred:t("Favoritos","Favorites"),
    inbox:t("Novedades","Updates"), hidden:t("Descartados","Dismissed")};
  const reset = () => { choose("all"); page(0); search(""); filter(""); };
  async function act(action,key="",space_id=param) {
    wait(true);
    try {
      if (action === "scan") {
        const r = await api.call("search_space_scan",{space_id});
        if (!r.issue) notify(shop ? t("Catálogo actualizado","Catalog refreshed") : t("Pistas nuevas","New leads") + " · " + r.added);
      } else {
        await api.call("search_space_update",{space_id,action,key,through:data.through});
      }
      if (action === "archive") window.location.hash="#/spaces";
      if (data.total-offset === 1 && offset && ["hide","restore","unstar","read","reopen"].includes(action)) page(offset-size);
      refresh(n=>n+1);
    } catch (e) { notify(e.message,"error"); } finally { wait(false); }
  }
  return <main className="ss space-y-4" ref={top}>
    {param && <a href="#/spaces">← {t("Mis búsquedas","My searches")}</a>}
    <div className="ss-bar">
      <h1>{param ? s?.name : t("Mis búsquedas","My searches")}</h1>
      {!param && <button className="btn btn-primary" onClick={()=>show({mode:"space"})}>+ {t("Nueva búsqueda","New search")}</button>}
      {s && !s.archived && <div className="ss-actions">
        <button className="btn" onClick={()=>show({mode:"space"})}>{t("Configurar","Settings")}</button>
        {!shop && <button className="btn" onClick={()=>show({mode:"entry"})}>+ {t("Añadir pista","Add lead")}</button>}
        <button className="btn btn-primary" disabled={busy} onClick={()=>act("scan")}>
          {busy ? "…" : shop ? t("Actualizar","Refresh") : t("Buscar en la web","Search web")}</button>
      </div>}
    </div>
    <ErrorBox error={error}/>
    {!param && <>
      <div className="ss-bar">
        <div className="ss-actions">{[false,true].map(value=><button key={String(value)} className="btn" aria-pressed={archived===value}
          onClick={()=>{archive(value);page(0);}}>{value ? t("Archivadas","Archived") : t("Activas","Active")}</button>)}</div>
        <a href="#/explore">{t("Catálogo general","Full catalog")} →</a>
      </div>
      <div className="ss-cards">{data?.cards?.map(c=><Preview key={c.space_id} card={c} restore={()=>act("reopen","",c.space_id)}/>)}</div>
      {data && !data.total && <p className="help">{archived ? t("No hay búsquedas archivadas.","No archived searches.") :
        t("Crea una tarjeta para separar sus ofertas, pistas y favoritos.","Create a card for its own deals, leads and favorites.")}</p>}
    </>}
    {s && (s.archived ? <button className="btn" onClick={()=>act("reopen")}>{t("Reabrir","Reopen")}</button> : <>
      <section className="ss-summary space-y-2">
        <div className="ss-stats"><b>{s.query}</b>
          {s.max_price && <span>≤ {cash(s.max_price)}</span>}{s.origin && <span>{s.origin}</span>}{s.minutes && <span>≤ {s.minutes} min</span>}
          <span>{shop ? t("Catálogo · 15 min","Catalog · 15 min") : s.daily ? t("Web diaria","Daily web") : t("Web manual","Manual web")}</span>
        </div>
        {s.notes && <p>{s.notes}</p>}
        {!shop && <small>{t("Consulta pública","Public query")} · {[s.query,s.context].filter(Boolean).join(" ")}</small>}
        {s.checked && <small>{t("Última consulta","Last check")} · {when(s.checked)}</small>}
        {s.issue && <p role="status">{s.issue==="running" ? t("Buscando…","Searching…") :
          t("Consulta incompleta. Se conservan las pistas anteriores.","Incomplete search. Existing leads have been retained.")}</p>}
      </section>
      {!shop && <Channels key={s.space_id} space={s} t={t} refresh={refresh} busy={busy} wait={wait}/>}
      <nav className="ss-tabs">{Object.entries(tabs).map(([k,v])=><button key={k} data-tab={k} aria-pressed={section===k}
        onClick={()=>{choose(k);page(0);}}>{v} <b>{data.counts[k]}</b></button>)}</nav>
      <div className="ss-controls">
        <input className="field" type="search" aria-label={t("Filtrar","Filter")} placeholder={t("Buscar dentro de esta tarjeta","Search this card")} value={text} maxLength={120} onChange={e=>search(e.target.value)}/>
        <select className="field" aria-label={t("Orden","Order")} value={sort} onChange={e=>{order(e.target.value);page(0);}}>
          <option value="priority">{t("Prioridad","Priority")}</option><option value="recent">{t("Más recientes","Newest")}</option>
          <option value="price">{t("Menor importe","Lowest cost")}</option>{!shop && <option value="travel">{t("Trayecto más corto","Shortest trip")}</option>}
        </select>
        {!!data.counts.inbox && <button className="btn" disabled={busy} onClick={()=>act("read")}>{t("Leer todas las novedades","Mark all updates read")}</button>}
      </div>
      {!loading && !data.items.length && <p className="help">{t("No hay resultados para esta vista.","No results in this view.")}</p>}
      {!shop && section!=="hidden" && !loading && data.items.length>0 && <Evidence key={s.space_id+":"+data.items.map(x=>x.key).join(",")} space={s} rows={data.items} t={t}/>}
      <div className={"ss-cards " + (shop ? "ss-products":"")}>
        {data.items.map(row=><Result key={row.key} row={row} space={s} act={act} edit={()=>show({mode:"entry",entry:row})} busy={busy || loading}/>)}
      </div>
      <button className="btn-link" disabled={busy} onClick={()=>act("archive")}>{t("Archivar y pausar búsqueda","Archive and pause search")}</button>
    </>)}
    {loading && <p role="status">{t("Cargando…","Loading…")}</p>}
    {data && (offset || data.total>size) ? <div className="ss-bar">
      <button className="btn" disabled={offset===0} onClick={()=>{page(offset-size);top.current?.scrollIntoView();}}>← {t("Anterior","Previous")}</button>
      <span>{offset+1}–{Math.min(data.total,offset+size)} / {data.total}</span>
      <button className="btn" disabled={offset+size>=data.total} onClick={()=>{page(offset+size);top.current?.scrollIntoView();}}>{t("Siguiente","Next")} →</button>
    </div> : null}
    {dialog && <Form {...dialog} space={s} close={()=>show(null)} saved={id=>{
      show(null); reset(); refresh(n=>n+1); if (id) window.location.hash=link(id);
    }}/>}
  </main>;
}
