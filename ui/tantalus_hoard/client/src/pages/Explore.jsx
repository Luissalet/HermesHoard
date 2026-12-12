import React, { useEffect, useRef, useState } from "react";
import { api } from "../api.js";
import { useApp } from "../context.js";
import { ExtLink, Icon, Field, useBusy, useLoad, ErrorBox } from "../components/ui.jsx";
import { money, clock, parseNum } from "../format.js";
import "./Explore.css";

const HEART = "M12 21S2 15 2 8.5a5.5 5.5 0 0110-3.1A5.5 5.5 0 0122 8.5C22 15 12 21 12 21Z";
const BOX = "M3 7l9-5 9 5v10l-9 5-9-5zM3 7l9 5 9-5M12 12v10M8 4l9 5";
const LIMIT = 24;
const compare = r => "#/compare?" + new URLSearchParams({ product_id: r.product_id, currency: r.currency });
const shipment = id => "/shipments/#/envio/" + encodeURIComponent(id) + "?from=family";
const modes = tr => ({ saved: tr("Solo guardar", "Save only"), inbox: tr("Buzón de Hermes", "Hermes inbox"), notify: tr("Buzón y canales configurados", "Inbox and configured channels") });

function useWords() {
  const { lang } = useApp();
  const tr = (es, en) => lang === "es" ? es : en;
  return { tr, cash: (n, currency) => money(n, currency, lang), stamp: ts => clock(ts, lang) };
}

function Photo({ item }) {
  const [index, useNext] = useState(0);
  const image = [item.image, ...(item.alternates || [])][index];
  return <div className="mk-photo">
    {image ? <img key={image} src={image} alt="" referrerPolicy="no-referrer" loading="lazy" onError={() => useNext(index + 1)} />
      : <div className="mk-placeholder"><Icon d={BOX} size={40} /><span>{item.fmt || item.store}</span></div>}
  </div>;
}

function Price({ item }) {
  const { tr, cash } = useWords();
  if (!item.price) return <strong>{tr("Sin stock confirmado", "No confirmed stock")}</strong>;
  return <div className="mk-price">
    <strong>{cash(item.price, item.currency)}</strong>
    {item.was ? <s>{cash(item.was, item.currency)}</s> : item.below_list && <span>{item.gap_pct}% {tr("vs. PVP", "vs list")}</span>}
  </div>;
}

function Product({ item, open, onSave, pending }) {
  const { tr, cash } = useWords();
  return <article className="mk-card">
    <button className="mk-primary" onClick={() => open({ type: "product", item })}>
      <Photo key={item.image} item={item} />
      {item.price && (item.was || item.below_list || item.new) && <span className="mk-badge">{item.was ? tr("Ha bajado", "Price drop") :
        item.below_list ? tr("Bajo PVP", "Below list") : tr("Nuevo", "New")}</span>}
      <div className="mk-copy">
        <small>{[item.store, item.lang].filter(Boolean).join(" · ")}</small>
        <h3 title={item.title}>{item.title}</h3>
        <Price item={item} />
        {item.since_saved < 0 ? <span className="mk-saving">{cash(-item.since_saved, item.currency)} {tr("menos desde que lo guardaste", "less since saved")}</span>
          : item.advantage > 0 && <span className="mk-saving">{cash(item.advantage, item.currency)} {tr("menos que la siguiente tienda", "below the next shop")}</span>}
      </div>
    </button>
    <button className="mk-heart" aria-pressed={!!item.saved} aria-label={item.saved ? tr("Gestionar favorito", "Manage favorite") : tr("Guardar favorito", "Save favorite")}
      disabled={pending} onClick={() => item.saved ? open({ type: "follow", item, rule: item.saved }) : onSave(item)}><Icon d={HEART} size={19} /></button>
    <div className="mk-actions">
      <a href={compare(item)}>{item.shops > 1 ? item.shops + tr(" tiendas", " shops") : tr("Comparar", "Compare")} →</a>
      <button className="btn-link" onClick={() => open({type: "follow", item, rule: item.saved, alert: true})}>
        {item.saved?.max_price ? "≤ " + cash(item.saved.max_price, item.currency) : tr("Avisarme", "Alert me")}</button>
    </div>
  </article>;
}

function Sheet({ close, children }) {
  const dialog = useRef(null);
  useEffect(() => {
    const el = dialog.current;
    el.showModal();
    return () => el.close();
  }, []);
  return <dialog ref={dialog} className="mk-sheet" onCancel={close} onClick={e => { if (e.target === dialog.current) close(); }}>
    <div className="mk-sheet-body">
      <button className="mk-close" aria-label={useWords().tr("Cerrar", "Close")} onClick={close}>×</button>
      {children}
    </div>
  </dialog>;
}

function Detail({ item, open }) {
  const { tr, cash, stamp } = useWords();
  const { data, error, loading } = useLoad(() => api.call("market_explore", {
    product_id: item.product_id, currency: item.currency, section: item.saved ? "saved" : "all",
  }), [item.product_id, item.currency]);
  const p = data?.items[0];
  return <div className="space-y-4">
    <h2>{tr("Dónde encontrarlo", "Where to find it")}</h2>
    <ErrorBox error={error} />
    {loading && <p>{tr("Comprobando ofertas…", "Checking offers…")}</p>}
    {data && !p && <p>{tr("Ya no hay precio disponible.", "No current price.")}</p>}
    {p && <>
      <div className="mk-detail">
        <Photo item={p} />
        <div className="space-y-2">
          <small>{[p.collection, p.fmt, p.lang].filter(Boolean).join(" · ")}</small>
          <h3>{p.title}</h3><Price item={p} />
          <button className="btn" onClick={() => open({ type: "follow", item: p, rule: p.saved })}>
            {p.saved ? tr("Gestionar favorito", "Manage favorite") : tr("Guardar y configurar aviso", "Save and set an alert")}</button>
        </div>
      </div>
      <p className="help">{tr("Precios sin portes. Comprueba vendedor, idioma y unidades en la tienda.", "Shipping excluded. Check seller, language and pack size at the shop.")}</p>
      {p.offers.map(o => <div key={o.url} className="mk-row">
        <div className="grow">
          <strong>{o.store}</strong> · {cash(o.price, p.currency)}
          <small>{stamp(o.checked)} · {o.direct ? tr("Tienda", "Shop") : tr("Radar", "Radar")}</small>
          <div className="mt-1 flex flex-wrap gap-3">
            <a href={o.page ? "#/target/" + o.page.target_id : "#/pages?" + new URLSearchParams({ url: o.url, title: p.title.slice(0,200) })}>
              {o.page ? tr("Ver ficha", "View page") : tr("Vigilar ficha", "Track page")}</a>
            <button className="btn-link" onClick={() => open({ type: "order", item: p, offer: o })}>{tr("Ya lo compré", "Already purchased")}</button>
          </div>
        </div>
        <ExtLink href={o.url}>{tr("Ver tienda", "Open shop")} ↗</ExtLink>
      </div>)}
      <a className="btn" href={compare(p)}>{tr("Comparar todas las ofertas", "Compare all offers")} →</a>
      <Suggestions item={p} open={open} />
    </>}
  </div>;
}

// A modal dialog sits above the app toast. Keep server validation visible inside it.
function useFormAction() {
  const [busy, run] = useBusy();
  const [error, update] = useState(null);
  return [busy, (key, fn) => run(key, async () => {
    update(null);
    try { await fn(); } catch (e) { update(e); }
  }), error];
}

function FollowForm({ item, rule, query, lang, currency, done, ceiling, alert }) {
  const { tr, cash } = useWords();
  const [mode, change] = useState(rule?.mode === "saved" && alert ? "inbox" : rule?.mode || "inbox");
  const [cap, setCap] = useState(String(rule?.max_price ?? ceiling ?? ""));
  const [web, allowWeb] = useState(!!rule?.web);
  const [busy, run, error] = useFormAction();
  const [removing, ask] = useState(false);
  const product = item?.product_id || rule?.product_id || "";
  const curr = rule?.currency || item?.currency || currency;
  const invalid = !!cap.trim() && !(parseNum(cap) > 0);
  const save = e => {
    e.preventDefault();
    run("save", async () => {
      await api.call("market_follow", { product_id: product, query: product ? "" : rule?.query || query,
        currency: curr, lang: rule?.lang || lang || "", mode, max_price: parseNum(cap), web: !product && web && mode !== "saved" });
      done(tr("Preferencias guardadas", "Preferences saved"));
    });
  };
  return <form className="space-y-4" onSubmit={save}>
    <h2>{product ? tr("Favorito y precio objetivo", "Favorite and target price") : tr("Seguir búsqueda", "Follow search")}</h2>
    <p>{rule?.title || item?.title || query} {rule?.lang || item?.lang || lang}</p>
    {item?.price && <p>{tr("Mínimo actual", "Current low")} · <strong>{cash(item.price, curr)}</strong></p>}
    <Field label={tr("Precio máximo opcional", "Optional price ceiling") + " (" + curr + ")"}>
      <input className="field" name="budget" inputMode="decimal" value={cap} onChange={e => setCap(e.target.value)} />
    </Field>
    <Field label={tr("Avisos", "Alerts")}>
      <select className="field" name="delivery" value={mode} onChange={e => change(e.target.value)}>
        {Object.entries(modes(tr)).map(([k, v]) => <option value={k} key={k}>{v}</option>)}
      </select>
    </Field>
    {mode !== "saved" && <>
      <p className="help">{tr("Cada 15 min se revisa el catálogo. Solo cuentan coincidencias nuevas y mínimos mejores que los ya vistos dentro de tu límite. La primera lectura no avisa.",
        "Catalog checked every 15 minutes. Only new matches and better lows within your limit count. The first reading is silent.")}</p>
      {!product && <label className="flex items-start gap-2"><input type="checkbox" className="mt-1" checked={web} onChange={e => allowWeb(e.target.checked)} />
        {tr("Enviar estas palabras a buscadores externos para descubrir más tiendas a diario.", "Send these keywords to external search engines daily to find more shops.")}</label>}
    </>}
    <ErrorBox error={error} />
    {invalid && <p role="alert">{tr("Introduce un precio positivo.", "Enter a positive price.")}</p>}
    <div className="flex flex-wrap gap-2">
      <button type="submit" className="btn btn-primary" disabled={invalid || !!busy.save || !!busy.remove}>{tr("Guardar", "Save")}</button>
      {rule && <button className="btn" type="button" disabled={!!busy.remove || !!busy.save} onClick={() => removing ? run("remove", async () => {
        await api.call("market_unfollow", { follow_id: rule.id }); done(tr("Eliminado de guardados", "Removed from saved"));
      }) : ask(true)}>{removing ? tr("Confirmar y borrar avisos asociados", "Confirm and remove associated updates") : tr("Quitar de guardados", "Remove from saved")}</button>}
    </div>
  </form>;
}

function OrderForm({ item, offer }) {
  const { tr } = useWords();
  const [number, setNumber] = useState("");
  const [ref, setRef] = useState("");
  const [busy, run, error] = useFormAction();
  const [result, record] = useState(null);
  const modules = useLoad(() => api.modules(), []);
  const enabled = modules.data?.modules?.some(m => m.id === "shipments" && m.enabled);
  const linked = offer?.page?.target_id;
  const save = e => {
    e.preventDefault();
    run("save", async () => {
      const row = linked ? await api.purchased({ source: "hoard://hermes/target/" + linked, tracking_number: number.trim(), order_ref: ref.trim() })
        : await api.shipment("shipment_add", { tracking_number: number.trim(), label: (item?.title || "").slice(0,120), merchant: (offer?.store || "").slice(0,60), check_now: false });
      record({ created: row.created, url: shipment(row.shipment_id || row.shipment.id) });
    });
  };
  return <form className="space-y-4" onSubmit={save}>
    <h2>{tr("Registrar un pedido", "Track a purchase")}</h2>
    {item && <p>{item.title} · {offer.store}</p>}
    <p className="help">{tr("Para compras realizadas fuera de Hermes. Solo se añade el seguimiento del envío.", "For purchases made elsewhere. This only records the shipment.")}</p>
    <ErrorBox error={modules.error || error} />
    {modules.data && !enabled && <a href="/">{tr("Envíos está desactivado. Ver funciones", "Shipments is off. View functions")} →</a>}
    {enabled && !result && <>
      <Field label={tr("Número de seguimiento", "Tracking number")}>
        <input className="field" name="tracking" value={number} minLength={6} maxLength={40} required={!linked} onChange={e => setNumber(e.target.value)} />
      </Field>
      {linked && <Field label={tr("Referencia del pedido", "Order reference")}>
        <input className="field" name="order" value={ref} maxLength={120} onChange={e => setRef(e.target.value)} /></Field>}
      <button className="btn btn-primary" disabled={!!busy.save || (!number.trim() && !(linked && ref.trim()))}>{tr("Añadir seguimiento", "Add tracking")}</button>
    </>}
    {result && <div role="status"><p>{result.created ? tr("Pedido registrado", "Order recorded") : tr("Este pedido ya estaba registrado", "Already tracked")}</p>
      <a href={result.url}>{tr("Ver envío", "View shipment")} →</a></div>}
  </form>;
}

function ParcelBoard({ open }) {
  const { tr, stamp } = useWords();
  const detail = useRef(null);
  const focusRoute = useRef(false);
  const [text, search] = useState("");
  const [state, set] = useState({ section:"active", query:"", offset:0, shipment_id:"" });
  const update = patch => set(old => ({ ...old, offset:0, shipment_id:"", ...patch }));
  const size = 8;
  const { data, error, loading } = useLoad(async () => {
    const modules = await api.modules();
    if (!modules.modules?.some(m => m.id === "shipments" && m.enabled)) return { off: true };
    return api.shipment("orders_board", { ...state, limit:size });
  }, [state]);
  const tabs = { active:tr("En curso","Active"), today:tr("Hoy","Today"), attention:tr("Revisar","Attention"),
    past:tr("Historial","Past"), all:tr("Todos","All") };
  const selected = data?.items?.find(i => i.id === data.route?.shipment_id);
  useEffect(() => {
    if (loading || !focusRoute.current) return;
    focusRoute.current = false;
    if (selected && window.matchMedia("(max-width:820px)").matches) {
      detail.current?.scrollIntoView({block:"start"});
    }
  }, [loading, selected]);
  const day = value => {
    if (!value) return "";
    const d = new Date(value.slice(0,10) + "T12:00:00");
    return isNaN(d) ? value : d.toLocaleDateString(tr("es-ES","en-GB"), {day:"numeric", month:"short", year:"numeric"});
  };
  function estimate(r) {
    if (r.action?.deadline) return tr("Recogida hasta ", "Pick up by ") + day(r.action.deadline);
    if (r.past) return (r.assumed ? tr("Entrega estimada · ", "Assumed delivered · ") : "") + stamp(r.delivered || r.updated);
    if (r.status === "out_for_delivery") return tr("En reparto", "Out for delivery");
    if (r.eta) {
      const {start, end, likely} = r.eta;
      const interval = start && end && start !== end && typeof Intl.DateTimeFormat.prototype.formatRange === "function" &&
        start < end && !isNaN(Date.parse(start)) && !isNaN(Date.parse(end))
        ? new Intl.DateTimeFormat(tr("es-ES","en-GB"), {day:"numeric", month:"short", year:"numeric", timeZone:"UTC"})
          .formatRange(new Date(start), new Date(end)) : day(likely || start || end);
      return tr("Previsión · ", "Expected · ") + interval;
    }
    return tr("Sin previsión", "No estimate");
  }
  const action = { customs_payment:tr("Revisar aduanas","Review customs"), customs_documents:tr("Documentación pendiente","Documents needed"),
    address:tr("Revisar dirección","Check address"), pickup:tr("Pendiente de recogida","Ready for pickup"),
    failed_attempt:tr("Reprogramar entrega","Rearrange delivery"), exception:tr("Revisar incidencia","Check exception") };
  const issue = r => action[r.action?.kind] || (r.late ? tr("Retraso","Late") : r.stalled ? tr("Sin respuesta","Checks failing") : "");
  return <section className="space-y-4">
    <form className="mk-search" onSubmit={e => { e.preventDefault(); update({ query:text.trim() }); }}>
      <input className="field" type="search" aria-label={tr("Buscar pedidos", "Search orders")} maxLength={100}
        value={text} placeholder={tr("Artículo, tienda, referencia, transportista o lugar", "Item, shop, reference, carrier or location")}
        onChange={e => { search(e.target.value); if (!e.target.value) update({query:""}); }} />
      <button className="btn">{tr("Buscar", "Search")}</button>
      <button type="button" className="btn btn-primary" onClick={() => open({type: "order"})}>{tr("Añadir seguimiento", "Add tracking")}</button>
    </form>
    <ErrorBox error={error} />
    {data?.off ? <a href="/">{tr("Envíos está desactivado. Ver funciones", "Shipments is off. View functions")} →</a> : <>
      <div className="mk-counts">{Object.entries(tabs).map(([k,v]) => <button key={k} aria-pressed={state.section === k}
        data-orders={k} onClick={() => update({section:k})}>{v} <b>{data?.counts?.[k] ?? "…"}</b></button>)}</div>
      {loading && !data && <p role="status">{tr("Cargando…","Loading…")}</p>}
      {data && !error && !data.items.length && <p>{tr("Sin pedidos en esta vista.", "No orders in this view.")}</p>}
      {selected && !error && <div className="mk-orders" aria-busy={loading}>
        <div className="mk-parcels">
          {data.items.map(r => <button className="mk-row" key={r.id} aria-pressed={selected.id === r.id}
            onClick={() => { focusRoute.current = true; set({...state, shipment_id:r.id}); }}>
            <Icon d={BOX} size={22} />
            <div className="grow">
              <small>{[r.merchant, r.carrier].filter(Boolean).join(" · ")}</small>
              <strong>{r.title}</strong>
              <small>{r.status_label}{r.assumed && tr(" (sin confirmar)", " (unconfirmed)")}</small>
              {issue(r) && <span className="mk-issue">{issue(r)}</span>}
            </div>
            <span>{estimate(r)}</span>
          </button>)}
          {data.total > size && <div className="mk-header">
            <button className="btn" disabled={!state.offset} onClick={() => update({offset:state.offset-size})}>← {tr("Anterior","Previous")}</button>
            <span>{state.offset+1}–{state.offset+data.items.length} / {data.total}</span>
            <button className="btn" disabled={state.offset+size >= data.total} onClick={() => update({offset:state.offset+size})}>{tr("Siguiente","Next")} →</button>
          </div>}
        </div>
        <aside className="mk-route space-y-3" ref={detail}>
          <small>{tr("Recorrido del envío", "Parcel journey")} · {selected.carrier}</small>
          <h2>{selected.title}</h2>
          <p>{selected.status_label} · {estimate(selected)}</p>
          {selected.location && <p>{tr("Última ubicación registrada", "Last recorded location")} · <strong>{selected.location}</strong></p>}
          {selected.action && <p className="mk-issue">{issue(selected)} {selected.action.days_left < 0 && tr("· Plazo vencido","· Deadline passed")}</p>}
          <a className="btn btn-primary" href={shipment(selected.id)}>{tr("Abrir seguimiento", "Open tracking")} →</a>
          {data.route.stops.length ? <ol>{data.route.stops.map((s,i) => <li key={i}>
            <strong>{s.location || s.status_label || tr("Actualización","Update")}</strong>
            <small>{s.location && s.status_label ? s.status_label + " · " : ""}{stamp(s.ts)}</small>
          </li>)}</ol> : <p className="help">{tr("Todavía no hay movimientos registrados.", "No tracking events yet.")}</p>}
          {data.route.more && <a href={shipment(selected.id)}>{tr("Ver todo el recorrido", "See full history")} →</a>}
        </aside>
      </div>}
      <a href="/shipments/">{tr("Abrir Envíos y viajes", "Open Shipments and trips")} →</a>
    </>}
  </section>;
}

function Suggestions({ item, open, currency }) {
  const { tr, cash } = useWords();
  const {data, loading, error} = useLoad(() => api.call("market_explore", item ?
    { section:"related", product_id:item.product_id, currency:item.currency, limit:4 } :
    { section:"picks", currency, limit:5 }), [item?.product_id, currency]);
  if (loading || error || !data?.items.length) return null;
  const why = { collection:tr("Misma colección","Same collection"), format:tr("Mismo formato","Same format"),
    search:tr("De tus búsquedas","From your searches"), deal:tr("En ofertas","In deals") };
  return <section className="space-y-3">
    <h2>{item ? tr("Otros productos", "Other products") : tr("Seguir explorando", "Keep exploring")}</h2>
    <div className="mk-picks">{data.items.map(r => <button key={r.product_id} onClick={() => open({type:"product",item:r})}>
      <Photo item={r} /><div><small>{why[r.reason]}</small><strong>{r.title}</strong><span>{cash(r.price,r.currency)}</span></div>
    </button>)}</div>
  </section>;
}

function Feed({ data, open, done, search }) {
  const { tr, stamp, cash } = useWords();
  const [busy, run] = useBusy();
  const labels = modes(tr);
  const names = new Map(data.follows.map(r => [r.id, r.title]));
  return <section className="mk-feed">
    <div className="space-y-3">
      <div className="flex items-center justify-between gap-2">
        <h2>{tr("Cambios de precio y hallazgos", "Price updates and discoveries")}</h2>
        {!!data.unread && !!data.moves.length && <button className="btn" disabled={busy.seen}
          onClick={() => run("seen", async () => {
            await api.call("market_seen", { through_id: data.moves[0].id });
            done(tr("Buzón actualizado", "Inbox updated"));
          })}>{tr("Marcar estos y anteriores como leídos", "Mark these and older as read")}</button>}
      </div>
      {!data.moves.length && <p className="help">{tr("Sigue una búsqueda o elige «Avisarme» en un producto. Aquí aparecerán las coincidencias nuevas y las bajadas.", "Follow a search or choose “Alert me” on an item. New matches and price drops will appear here.")}</p>}
      {data.moves.map(m => <a key={m.id} href={compare(m)} className="mk-row" data-new={!m.seen}>
        <div className="grow">
          <small>{names.get(m.follow_id)} · {stamp(m.observed)}</small>
          <strong>{m.title}</strong>
          <small>{m.store} · {m.before ? tr("Nuevo mínimo", "New low") : tr("Nueva coincidencia", "New match")}</small>
        </div><Price item={{...m, was: m.before}} /> →
      </a>)}
      {!!data.leads.length && <>
        <h2>{tr("Otras tiendas por comprobar", "More shops to check")}</h2>
        <p className="help">{tr("Pistas sin verificar. No cuentan como stock ni entran en la comparación.", "Unverified leads. Excluded from stock and prices.")}</p>
        {data.leads.map(l => <div className="mk-row" key={l.follow_id + l.url}>
          <div className="grow"><small>{names.get(l.follow_id)} · {l.host}</small><ExtLink href={l.url}>{l.title || l.host} ↗</ExtLink></div>
          <a href={"#/pages?" + new URLSearchParams({url: l.url, title: l.title?.slice(0,200) || l.host})}>{tr("Vigilar ficha", "Track page")}</a>
        </div>)}
      </>}
    </div>
    <aside className="space-y-3">
      <h2>{tr("Tus seguimientos", "Your watchlist")} · {data.follows.length}</h2>
      {!data.follows.length && <button className="btn" onClick={() => search()}>{tr("Explorar productos", "Explore products")}</button>}
      {data.follows.map(r => <div key={r.id} className="mk-row">
        <div className="grow">
          {r.product_id ? <a href={compare(r)}>{r.title}</a> : <button className="btn-link" onClick={() => search(r)}>{r.title}</button>}
          <small>{[labels[r.mode], r.lang, r.max_price ? "≤ " + cash(r.max_price, r.currency) : r.currency].filter(Boolean).join(" · ")}</small>
          {r.web && <small>{tr("Web diaria", "Daily web")} · {r.web_checked ? stamp(r.web_checked) : tr("Pendiente", "Pending")}
            {r.web_issues?.length > 0 && tr(" · Algunas fuentes no respondieron", " · Some sources unavailable")}</small>}
        </div>
        <button className="btn" onClick={() => open({type: "follow", rule: r})}>{tr("Editar", "Edit")}</button>
      </div>)}
    </aside>
  </section>;
}

function Stores({ stores, choose }) {
  const { tr, stamp } = useWords();
  const sites = { retailer: tr("Tienda", "Shop"), marketplace: "Marketplace", unknown: tr("Sin clasificar", "Unclassified") };
  return <section className="space-y-4">
    <p className="help">{tr("Ordenadas por productos al mejor precio, incluidos empates. Solo comparamos si hay varias tiendas. Los precios excluyen portes.",
      "Ranked by best prices, including ties. Only products with competitors count. Shipping excluded.")}</p>
    <div className="mk-stores">
      {stores.map(shop => <button key={shop.store} className="mk-card" onClick={() => choose(shop.store)}>
        <div className="mk-samples">
          {shop.examples.length ? shop.examples.map((src,i) => <Photo key={i} item={{image:src}} />) : <Photo item={{}} />}
        </div>
        <div className="mk-copy">
          <small>{sites[shop.site]} · {stamp(shop.checked)}</small>
          <h3>{shop.store}</h3>
          <strong>{shop.products} {tr("productos en stock", "products in stock")} →</strong>
          <p className="mk-saving">{shop.compared ? shop.best + tr(" al mejor precio de ", " best prices out of ") + shop.compared + tr(" comparables", " comparable") :
            tr("Sin otra tienda para comparar", "No competing shop")}</p>
        </div>
      </button>)}
    </div>
  </section>;
}

const defaults = { query: "", store: "", exact: false, lang: "", currency: "EUR", cap: "", sort: "popular" };

const sections = ["all", "shops", "deals", "new", "interests", "saved", "inbox", "orders"];

export default function Explore({query}) {
  const { tr } = useWords();
  const { notify } = useApp();
  const requested = query?.get("section");
  const section = sections.includes(requested) ? requested : "all";
  const select = key => { window.location.hash = "#/explore" + (key === "all" ? "" : "?section=" + key); };
  const [offset, setOffset] = useState(0);
  const [filters, set] = useState(defaults);
  const [active, apply] = useState(defaults);
  const [modal, open] = useState(null);
  useEffect(() => { open(null); setOffset(0); }, [section]);
  const [version, refresh] = useState(0);
  const [busy, run] = useBusy();
  const top = useRef(null);
  const catalog = section !== "orders" && section !== "inbox";
  const cap = parseNum(filters.cap);
  const invalid = !!filters.cap.trim() && !(cap > 0);
  useEffect(() => {
    const timer = setTimeout(() => { apply(filters); setOffset(0); }, 320);
    return () => clearTimeout(timer);
  }, [filters]);
  const change = key => e => set({ ...filters, [key]: e.target.value, ...(key === "store" ? {exact:false} : {}) });
  const switchTo = key => { select(key); setOffset(0); apply(filters); };
  const search = rule => {
    const next = rule ? { ...defaults, query: rule.query, currency: rule.currency, lang: rule.lang, cap: String(rule.max_price ?? "") } : defaults;
    set(next); apply(next); select("all"); setOffset(0);
  };
  const done = message => { open(null); refresh(n => n + 1); if (message) notify(message); };
  const { data, error, loading } = useLoad(async () => {
    if (section === "orders") return null;
    if (section === "inbox") return api.call("market_feed", { limit: LIMIT, offset });
    if (active.cap.trim() && !(parseNum(active.cap) > 0)) return null;
    return api.call("market_explore", {section, limit: LIMIT, offset, sort: active.sort, currency: active.currency,
      query: active.query.trim(), lang: active.lang.trim(), max_price: parseNum(active.cap), store: active.store.trim(), exact_store: active.exact});
  }, [section, active, offset, version]);
  const onSave = item => run("save", async () => {
    await api.call("market_follow", { product_id: item.product_id, currency: item.currency, mode: "saved" });
    done(tr("Guardado en favoritos", "Added to favorites"));
  });
  const tabs = {all: tr("Todo", "All"), shops: tr("Tiendas", "Shops"), deals: tr("Ofertas", "Deals"), new: tr("Esta semana", "This week"),
    interests: tr("Para ti", "For you"), saved: tr("Favoritos", "Favorites"), inbox: tr("Buzón", "Inbox"), orders: tr("Pedidos", "Orders")};
  const page = delta => { setOffset(Math.max(0, offset + delta)); top.current?.scrollIntoView(); };
  return <div ref={top} className="market space-y-4">
    <div className="mk-header">
      <h1>{tr("Explorar", "Explore")}</h1>
      <a href="#/spaces">{tr("Mis búsquedas", "My searches")} →</a>
      <a href={"#/compare?" + new URLSearchParams({ q:filters.query.trim(),currency:filters.currency })}>{tr("¿Merece la pena este precio?", "Is this a good price?")} →</a>
    </div>
    <nav className="mk-tabs" aria-label={tr("Catálogo", "Catalog")}>
      {Object.entries(tabs).map(([k,v]) => <button key={k} data-section={k} aria-current={section === k ? "page" : undefined}
        onClick={() => switchTo(k)}>{v}{k === "inbox" && data?.unread > 0 && <b>{data.unread}</b>}</button>)}
    </nav>
    {catalog && <>
      <form className="mk-search" onSubmit={e => { e.preventDefault(); apply(filters); setOffset(0); }}>
        <input aria-label={tr("Producto", "Product")} type="search" className="field" placeholder={tr("Buscar por producto, colección o formato", "Product, collection or format")}
          name="keywords" value={filters.query} maxLength={200} onChange={change("query")} />
        <input aria-label={tr("Tienda", "Shop")} className="field" placeholder={tr("Tienda", "Shop")} maxLength={120} value={filters.store} onChange={change("store")} />
        <input aria-label={tr("Idioma", "Language")} className="field" placeholder={tr("Idioma", "Language")} maxLength={20} value={filters.lang} onChange={change("lang")} />
        <input aria-label={tr("Precio máximo", "Max price")} className="field" placeholder={tr("Hasta", "Up to")} inputMode="decimal" value={filters.cap} onChange={change("cap")} />
        <select className="field" aria-label={tr("Moneda", "Currency")} value={filters.currency} onChange={change("currency")}>
          {["EUR", "USD", "GBP", "JPY"].map(c => <option key={c}>{c}</option>)}
        </select>
        {section !== "shops" && <button className="btn btn-primary" type="button" disabled={filters.query.trim().length < 2 || invalid || !!filters.store.trim() || loading || active !== filters || !data?.items}
          title={tr("Escribe dos caracteres y deja la tienda vacía para seguir todas las tiendas", "Enter two characters, leave shop blank to follow across stores")}
          onClick={() => open({type:"follow", rule:data.search, query: filters.query.trim(), lang: filters.lang.trim(), currency: filters.currency, ceiling: cap})}>
          {data?.search ? tr("Editar búsqueda", "Edit search") : tr("Seguir búsqueda", "Follow search")}</button>}
      </form>
      {invalid && <p role="alert">{tr("Introduce un precio máximo positivo.", "Enter a positive price ceiling.")}</p>}
      <div className="mk-header">
        <div aria-live="polite">{loading ? tr("Buscando…", "Searching…") : data && <strong>{data.total} {data.stores ? tr("tiendas", "shops") : tr("productos", "products")}</strong>}
          {Object.keys(defaults).some(k => filters[k] !== defaults[k]) && <button className="btn-link ml-3" onClick={() => set(defaults)}>{tr("Limpiar", "Clear")}</button>}
        </div>
        {section !== "shops" && <select className="field" aria-label={tr("Orden", "Sort")} value={filters.sort} onChange={change("sort")}>
          <option value="popular">{tr("Más tiendas", "Most shops")}</option><option value="price">{tr("Menor precio", "Lowest price")}</option>
          <option value="recent">{tr("Más recientes", "Newest")}</option><option value="savings">{tr("Mayor diferencia", "Biggest gap")}</option>
        </select>}
      </div>
      {section !== "shops" && filters.store.trim() && <p className="help">{tr("Filtrado por tienda. Para seguir una búsqueda en todas, ", "Filtered by shop. To follow across shops, ")}
        <button className="btn-link" onClick={() => set({...filters, store:"", exact:false})}>{tr("quitar tienda", "clear shop")}</button>.</p>}
      {section === "shops" && data?.stores && <Stores stores={data.stores} choose={store => {
        const next = {...filters, store, exact:true};
        set(next); apply(next); setOffset(0); select("all"); top.current?.scrollIntoView();
      }} />}
      {section === "deals" && <p className="help">{tr("Bajadas en 48 h, precios inferiores al PVP o mejores que en otra tienda. Sin portes.", "Drops within 48h, below list or lower than another shop. Excludes delivery.")}</p>}
      {section === "interests" && <p className="help">{tr("Según tus búsquedas guardadas y sus límites de precio.", "Based on saved searches and price limits.")} <button className="btn-link" onClick={() => switchTo("inbox")}>{tr("Gestionar", "Manage")} →</button></p>}
      {!loading && data?.total === 0 && <div className="mk-empty">
        <h2>{section === "saved" && !data.saved ? tr("Guarda productos con el corazón", "Save items using the heart") :
          section === "interests" && !data.searches ? tr("Sigue una búsqueda para personalizar esta sección", "Follow a search to personalize this section") :
          tr("Sin resultados para estos filtros", "No results for these filters")}</h2>
        <button className="btn" onClick={() => search()}>{tr("Ver todo el catálogo", "Browse all products")}</button>
        {filters.query.trim().length > 1 && <a href={"#/compare?" + new URLSearchParams({q:filters.query.trim(), currency:filters.currency})}>{tr("Buscar en otras tiendas", "Search other shops")} →</a>}
      </div>}
      <div className="mk-grid" aria-busy={loading}>
        {data?.items?.map(item => <Product key={item.product_id} item={item} open={open} onSave={onSave} pending={!!busy.save || loading} />)}
      </div>
    </>}
    <ErrorBox error={error} />
    {section === "inbox" && data?.moves && <Feed data={data} open={open} done={done} search={search} />}
    {section === "orders" && <>
      <ParcelBoard key={version} open={open} />
      <Suggestions open={open} currency={filters.currency} />
    </>}
    {section === "saved" && !filters.query && !filters.lang && !filters.store && !filters.cap &&
      <Suggestions key={version} open={open} currency={filters.currency} />}
    {(offset > 0 || data?.total > LIMIT) && <div className="flex gap-4 items-center justify-center">
      <button className="btn" disabled={!offset || loading} onClick={() => page(-LIMIT)}>← {tr("Anterior", "Previous")}</button>
      <span>{1 + offset / LIMIT} / {Math.ceil((data?.total || 1) / LIMIT)}</span>
      <button className="btn" disabled={offset + LIMIT >= data?.total || loading} onClick={() => page(LIMIT)}>{tr("Siguiente", "Next")} →</button>
    </div>}
    {modal && <Sheet key={modal.type + (modal.item?.product_id || "")} close={() => modal.type === "order" ? done() : open(null)}>
      {modal.type === "product" && <Detail {...modal} open={open} />}
      {modal.type === "follow" && <FollowForm {...modal} done={done} />}
      {modal.type === "order" && <OrderForm {...modal} />}
    </Sheet>}
  </div>;
}
