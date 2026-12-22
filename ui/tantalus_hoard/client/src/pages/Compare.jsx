import React, { useEffect, useState } from "react";
import { api, errorText } from "../api.js";
import { useApp } from "../context.js";
import { ExtLink, Field, StatePill } from "../components/ui.jsx";
import { clock, money, parseNum } from "../format.js";
import "./Compare.css";
import { Delivery } from "./Delivery.jsx";
import { PageBadge } from "./Pages.jsx";

const size = 40;
const initial = { query: "", store: "", state: "", site: "", group_by: "", sort: "best", descending: false,
  lang: "", currency: "EUR", pvp: "", max_price: "", max_over_pct: "", max_over_amount: "", quoted_price: "", product_id: "", offset: 0 };
const numeric = ["max_price", "max_over_pct", "max_over_amount", "pvp", "quoted_price"];
const signed = (n, format) => (n > 0 ? "+" : "") + format(n);

function Leads({ query, tr, sites, lang }) {
  const [results, setResults] = useState(null);
  const [inspected, setInspected] = useState({});
  const [busy, setBusy] = useState("");
  const [error, setError] = useState("");
  const [watcher, setWatcher] = useState("");
  async function run(name, url) {
    setBusy(url || name);
    setError("");
    try {
      if (url) {
        const r = await api.call("inspect_url", { url });
        setInspected(prev => ({ ...prev, [url]: r.offers || [] }));
      } else if (name === "watcher_add") {
        const r = await api.call(name, { name: query });
        setWatcher(r.watcher_id);
      } else {
        setResults(await api.call(name, { query }));
      }
    } catch (e) { setError(errorText(e)); }
    finally { setBusy(""); }
  }
  if (query.length < 2) return null;
  return <section className="space-y-2">
    <div className="flex flex-wrap items-center gap-2">
      <button className="btn" disabled={!!busy} onClick={() => run("offer_discover")}>
        {busy === "offer_discover" ? tr("Buscando…", "Searching…") : tr("Buscar en otras tiendas", "Search other shops")}
      </button>
      {watcher ? <a href={"#/watchers/" + watcher}>{tr("Ver vigilante", "Open watcher")}</a> :
        <button className="btn" disabled={!!busy || query.length > 200} onClick={() => run("watcher_add")}>
          {tr("Vigilar búsqueda a diario", "Watch search daily")}
        </button>}
      {results && <button className="btn-link" onClick={() => setResults(null)}>{tr("Ocultar", "Hide")}</button>}
    </div>
    {error && <p role="alert">{error}</p>}
    {results && <div className="panel space-y-2">
      <h3>{tr("Páginas por comprobar", "Pages to check")} · {results.leads.length}</h3>
      {!!Object.keys(results.errors || {}).length && <p className="help">{tr("Algún buscador no respondió.", "Some search engines did not respond.")}</p>}
      {results.leads.map(item => <div key={item.url} className="compare-lead">
        <div className="flex flex-wrap items-center gap-2">
          <ExtLink href={item.url} className="font-semibold">{item.title || item.host} ↗</ExtLink>
          <span className="help">{item.host} · {sites[item.site]} {item.new_site && tr("· Nueva", "· New")}</span>
          <button className="btn btn-sm" disabled={!!busy} onClick={() => run("inspect_url", item.url)}>
            {busy === item.url ? "…" : tr("Comprobar precio y stock", "Check price and stock")}
          </button>
        </div>
        {inspected[item.url]?.length === 0 && <span className="help">{tr("Sin oferta verificable", "No verifiable offer")}</span>}
        {inspected[item.url]?.slice(0, 5).map((o, i) => <div key={i} className="mt-1 flex flex-wrap items-center gap-2">
          {o.title} {o.seller} <strong>{o.currency ? money(o.price, o.currency, lang) : o.price}</strong> <StatePill state={o.availability} />
        </div>)}
      </div>)}
    </div>}
  </section>;
}

export default function Compare() {
  const { lang, t, route } = useApp();
  const tr = (es, en) => lang === "es" ? es : en;
  const [f, set] = useState(() => ({ ...initial, query: route.query.get("q") || "",
    product_id: route.query.get("product_id") || "", currency: route.query.get("currency") || "EUR" }));
  const [data, show] = useState(null);
  const [error, fail] = useState("");
  const [message, tell] = useState("");
  const [revision, refresh] = useState(0);
  const update = patch => { set(prev => ({ ...prev, offset: 0, ...patch })); tell(""); };
  const display = n => money(n, f.currency, lang);
  const pct = n => n.toLocaleString(lang, { maximumFractionDigits: 2 }) + "%";
  const sites = { retailer: tr("Tienda conocida", "Known shop"), marketplace: "Marketplace",
    unknown: tr("Sin clasificar", "Unrated"), flagged: tr("Web sospechosa", "Flagged") };
  const states = Object.fromEntries(["IN_STOCK", "PREORDER", "OUT_OF_STOCK", "UNKNOWN"].map(k => [k, t("state_" + k)]));
  const groups = { store: tr("Tienda", "Shop"), product_id: tr("Producto", "Product"), price: tr("Precio", "Price"),
    gap_pct: tr("Frente al PVP", "vs list price"), state: "Stock", site: tr("Fiabilidad web", "Site profile") };
  const sorts = { ...groups, title: groups.product_id, checked: tr("Última lectura", "Last checked"), last_stock: tr("Último stock", "Last stock") };
  delete sorts.product_id;

  useEffect(() => {
    let current = true;
    show(null);
    fail("");
    const args = { ...f, limit: size };
    for (const k of numeric) {
      args[k] = parseNum(f[k]);
      if (f[k].trim() && (args[k] == null || (["pvp", "quoted_price"].includes(k) && args[k] <= 0) || (k === "max_price" && args[k] < 0))) {
        fail(tr("Revisa los importes y porcentajes.", "Check amounts and percentages."));
        return;
      }
    }
    const timer = setTimeout(() => {
      api.call("offer_compare", args).then(r => { if (current) show(r); }).catch(e => { if (current) fail(errorText(e)); });
    }, 260);
    return () => { current = false; clearTimeout(timer); };
  }, [f, revision, lang]);

  async function save(pvp) {
    try {
      await api.call("offer_reference_set", { product_id: f.product_id, currency: f.currency, pvp });
      update({ pvp: "" });
      tell(pvp ? tr("PVP guardado", "List price saved") : tr("PVP eliminado", "Saved price cleared"));
    } catch (e) { fail(errorText(e)); }
  }
  function field(key, label, options, placeholder) {
    const props = { className: "field", name: key, value: f[key], onChange: e => update({ [key]: key === "sort" && !e.target.value ? "best" : e.target.value,
      ...(["query", "currency"].includes(key) ? { product_id: "" } : {}) }) };
    return <Field label={label} className={"cmp-" + key}>
      {options ? <select {...props}>{key !== "sort" && <option value="">{key === "group_by" ? tr("Sin agrupar", "Ungrouped") : tr("Todos", "All")}</option>}
        {Object.entries(options).map(([v, text]) => <option key={v} value={v}>{text}</option>)}</select> :
        <input {...props} inputMode={numeric.includes(key) ? "decimal" : "text"} placeholder={placeholder}
          type={numeric.includes(key) ? "text" : "search"} maxLength={key === "query" ? 250 : 100} />}
    </Field>;
  }
  const best = data?.cheapest_match;
  const q = data?.quote;
  const first = data?.offers[0];
  const groupName = r => ({ product_id: r.title, store: r.store, state: states[r.state], site: sites[r.site],
    price: display(r.price), gap_pct: r.gap_pct == null ? "—" : signed(r.gap_pct, pct) })[f.group_by];
  const section = (start = 0) => {
    update({ offset: start });
    document.getElementById("compare-results")?.scrollIntoView({ block: "start" });
  };
  return <div className="compare space-y-3">
    <header className="flex flex-wrap items-center justify-between gap-2">
      <h1>{tr("Comparar ofertas", "Compare offers")}</h1>
      <a className="btn" href="#/explore">{tr("Explorar", "Explore")}</a>
      <div className="flex gap-3">
        <button className="btn-link" onClick={() => update(initial)}>{tr("Limpiar filtros", "Clear filters")}</button>
        <button className="btn" onClick={() => refresh(n => n + 1)}>{tr("Actualizar", "Refresh")}</button>
      </div>
    </header>
    <div className="panel space-y-3">
      <div className="cmp-grid">
        {field("query", tr("Producto o edición", "Product or edition"), null, tr("Busca por nombre o colección", "Search by name or set"))}
        {field("store", groups.store)}
        {field("state", "Stock", states)}
        {field("site", groups.site, sites)}
        {field("lang", tr("Idioma", "Language"), null, "ES, EN…")}
      </div>
      <div className="cmp-grid">
        <Field label={tr("Moneda", "Currency")}><select className="field" value={f.currency} onChange={e => update({ currency: e.target.value,
          product_id: "", pvp: "", quoted_price: "", max_price: "", max_over_amount: "" })}>
          {["EUR", "USD", "GBP", "CHF", "DKK", "NOK", "SEK", "PLN", "JPY"].map(c => <option key={c}>{c}</option>)}</select></Field>
        {field("quoted_price", tr("Lo he visto a", "Price seen"))}
        {field("pvp", tr("PVP de referencia", "List price"))}
        {field("max_over_pct", tr("Máx. sobre PVP (%)", "Max above list (%)"))}
        {field("max_over_amount", tr("Máx. sobre PVP", "Max above list") + " (" + f.currency + ")")}
        {field("max_price", tr("Precio máximo", "Max price"))}
      </div>
      <div className="flex flex-wrap items-center gap-3">
        {f.product_id && <button className="btn" onClick={() => update({ product_id: "", pvp: "" })}>{tr("Todos los productos", "All products")} ×</button>}
        {f.product_id && first && parseNum(f.pvp) > 0 && <button className="btn btn-primary" onClick={() => save(parseNum(f.pvp))}>{tr("Guardar PVP del producto", "Save list price")}</button>}
        {f.product_id && first?.pvp_source === "saved" && <button className="btn" onClick={() => save(null)}>{tr("Quitar PVP guardado", "Remove saved price")}</button>}
        <span className="help">{message || tr("El PVP escrito se aplica a esta consulta. Los límites sobre PVP excluyen ofertas sin referencia.",
          "List price applies to this search. Caps above list exclude offers without a reference.")}</span>
      </div>
    </div>
    <Delivery key={JSON.stringify([f.query,f.lang])} query={f.query.trim()} language={f.lang} tr={tr} />
    <Leads key={f.query} query={f.query.trim()} tr={tr} sites={sites} lang={lang} />
    <div id="compare-results" className="space-y-3">
      {error && <p role="alert" className="banner banner-danger">{error}</p>}
      {data && (q || best && f.query) && <div className="cmp-summary space-y-1" role="status">
        {best && <p>{tr("Mínimo en stock", "Lowest in stock")} · <strong>{display(best.price)}</strong> · <ExtLink href={best.url} className="font-semibold">{best.store} ↗</ExtLink> · {best.title} {best.lang}</p>}
        {q && !best && <p>{tr("Sin precio en stock para comparar.", "No in-stock price to compare.")}</p>}
        {q?.vs_best != null && <p className="font-semibold">{q.vs_best === 0 ? tr("Iguala el mínimo.", "Matches the lowest price.") :
          q.vs_best > 0 ? tr("Podrías ahorrar ", "You could save ") + display(q.vs_best) :
          display(-q.vs_best) + tr(" por debajo del mínimo.", " below the lowest price.")}</p>}
        {q?.vs_pvp != null && <p>{tr("Precio visto frente al PVP", "Seen price vs list")} · {signed(q.vs_pvp, display)} ({signed(q.vs_pvp_pct, pct)})</p>}
        {data.products > 1 && <p>{tr("Hay varios productos. Pulsa el nombre para comparar solo esa edición.", "Multiple products. Select a name to compare one edition.")}</p>}
        <p className="help">{tr("Sin portes. Revisa idioma, cantidad y vendedor antes de comprar.", "Shipping excluded. Check language, quantity and seller.")}</p>
      </div>}
      <div className="flex flex-wrap items-end gap-3">
        <h2 className="mr-auto pb-1" aria-live="polite">{data ? data.total + tr(" ofertas", " offers") + " · " + data.available + tr(" en stock con precio", " priced in stock") : error ? "" : tr("Comparando…", "Comparing…")}</h2>
        {field("group_by", tr("Agrupar por", "Group by"), groups)}
        {field("sort", tr("Ordenar por", "Sort by"), { best: tr("Disponibilidad y precio", "Stock and price"), ...sorts })}
        {f.sort && f.sort !== "best" && <button className="btn" aria-label={tr("Invertir orden", "Reverse order")} onClick={() => update({ descending: !f.descending })}>{f.descending ? "↓" : "↑"}</button>}
      </div>
      {data?.total === 0 && <p className="panel">{tr("Sin coincidencias. Prueba con menos palabras o amplía los límites.", "No matches. Try fewer words or relax price limits.")}</p>}
      {first && <table><thead><tr>{Object.entries(groups).map(([k, text]) => <th key={k}>{text}</th>)}</tr></thead>
        <tbody>{data.offers.map((r, i) => <React.Fragment key={i}>
          {f.group_by && (!i || data.offers[i - 1][f.group_by] !== r[f.group_by]) &&
            <tr className="cmp-group"><th colSpan="6">{groupName(r)} · {r.group_size}</th></tr>}
          <tr className="cmp-offer">
            <td>{r.url ? <ExtLink href={r.url} className="font-semibold">{r.store} ↗</ExtLink> : r.store}
              <small>{r.direct ? tr("Lectura directa", "Direct reading") : r.source}</small>
              {r.page ? <a className="mt-1 inline-block" href={"#/target/" + r.page.target_id}>
                <PageBadge page={r.page} /><small>{tr("Ver ficha", "View page")} →</small>
              </a> : r.url && <a className="mt-1 inline-block text-xs" href={"#/pages?" + new URLSearchParams({url: r.url, title: r.title.slice(0, 200)})}>
                {tr("Vigilar ficha", "Track page")} →
              </a>}</td>
            <td><button className="btn-link text-left" onClick={() => update({ product_id: r.product_id })}>{r.title}</button>
              <small>{[r.fmt, r.lang].filter(Boolean).join(" · ")}</small></td>
            <td><strong>{display(r.price)}</strong></td>
            <td>{r.gap_pct == null ? tr("Sin PVP", "No list price") : <><strong style={{ color: r.gap > 0 ? "var(--warn)" : "var(--ok)" }}>{signed(r.gap_pct, pct)}</strong>
              <small>{signed(r.gap, display)} · PVP {display(r.pvp)}</small></>}</td>
            <td><StatePill state={r.state} />
              <small>{r.state === "IN_STOCK" ? clock(r.checked, lang) : r.last_stock ? tr("Último stock ", "Last in stock ") + clock(r.last_stock, lang)
                : r.last_available ? tr("Disponible ", "Available ") + clock(r.last_available, lang) : tr("Lectura ", "Checked ") + clock(r.checked, lang)}</small></td>
            <td>{sites[r.site]}<small>{r.reads_ok_failed?.some(Boolean) ? r.reads_ok_failed.join(" ✓ / ") + tr(" fallos", " failed") : tr("Sin historial web", "No web history")}</small></td>
          </tr>
        </React.Fragment>)}</tbody></table>}
      <p className="help">{tr("El perfil y las lecturas correctas o fallidas describen la página. No garantizan al vendedor. El radar incluye preventas en la última disponibilidad. Tras 24 h sin confirmar, el stock figura como desconocido.",
        "Site profiles and successful or failed reads do not guarantee seller reliability. Radar availability includes preorders. Stock becomes unknown after 24 hours without confirmation.")}</p>
      {data && (f.offset > 0 || data.total > size) && <div className="flex items-center justify-center gap-3">
        <button className="btn" disabled={!f.offset} onClick={() => section(Math.max(0, f.offset - size))}>{tr("Anterior", "Previous")}</button>
        {f.offset + 1}–{Math.min(data.total, f.offset + size)} / {data.total}
        <button className="btn" disabled={f.offset + size >= data.total} onClick={() => section(f.offset + size)}>{tr("Siguiente", "Next")}</button>
      </div>}
    </div>
  </div>;
}
