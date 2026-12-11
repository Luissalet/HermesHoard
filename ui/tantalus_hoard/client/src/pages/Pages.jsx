import React, { useEffect, useState } from "react";
import { api } from "../api.js";
import { useApp } from "../context.js";
import { Chip, ErrorBox, ExtLink, Field, StatePill, useBusy, useLoad } from "../components/ui.jsx";
import { clock, money } from "../format.js";

function words(lang) {
  const tr = (es, en) => lang === "es" ? es : en;
  const states = {
    visible: tr("Publicada", "Published"), missing: tr("No disponible", "Page unavailable"),
    pending: tr("Posible retirada", "Possible removal"), uncertain: tr("Sin confirmar", "Unconfirmed"),
    waiting: tr("Sin comprobar", "Not checked"),
  };
  const modes = {
    silent: tr("Solo historial", "History only"), appearance: tr("Publicación y regreso", "Publication and return"),
    changes: tr("También retiradas", "Also removals"),
  };
  return { tr, states, modes };
}

export function PageBadge({ page }) {
  const { lang } = useApp();
  const { states, tr } = words(lang);
  const tone = { visible: "chip-ok", missing: "chip-danger", pending: "chip-warn" }[page.status];
  return <Chip className={tone || ""}>{page.paused ? tr("En pausa", "Paused") : states[page.status]}</Chip>;
}

function options(items) {
  return Object.entries(items).map(([v, name]) => <option key={v} value={v}>{name}</option>);
}

export function PageDetails({ target }) {
  const { t, lang, notify } = useApp();
  const { tr, states, modes } = words(lang);
  const [busy, run] = useBusy();
  const { data, error, reload } = useLoad(() => api.call("page_status", { target_id: target.id }), [target.id, target.last_check_ts, target.url]);
  const p = data?.pages?.[0];
  const change = mode => run("save", async () => {
    await api.call("page_track", { target_id: target.id, alerts: mode });
    await reload();
    notify(tr("Avisos de ficha guardados", "Page alerts saved"));
  });
  if (error) return <ErrorBox error={error} />;
  if (!p || p.target_id !== target.id) return null;
  return <section className="panel space-y-3">
    <div className="flex flex-wrap items-center justify-between gap-3">
      <div>
        <div className="flex flex-wrap items-center gap-2"><h2>{tr("Ficha de producto", "Product page")}</h2><PageBadge page={p} /></div>
        <p className="help">{p.last_visible ? tr("Última vez publicada", "Last seen online") + " · " + clock(p.last_visible, lang)
          : tr("Todavía no se ha visto publicada.", "Not yet seen online.")}</p>
      </div>
      <Field label={tr("Avisos de la ficha", "Page alerts")}>
        <select name="page-alerts" className="field" disabled={busy.save} value={p.alerts} onChange={e => change(e.target.value)}>{options(modes)}</select>
      </Field>
    </div>
    {p.status === "pending" && <p>{tr("Falta una segunda lectura antes de confirmar la retirada.", "A second reading is needed to confirm removal.")}</p>}
    {p.signal === "redirect" && <p>{tr("La tienda redirige el enlace. Comprueba el destino.", "The store redirected this link. Check its destination.")}</p>}
    {p.history?.length > 0 && <ol className="space-y-2">
      {p.history.map(h => <li className="flex flex-wrap items-baseline gap-x-4" key={h.at}>
        <span className="help">{clock(h.at, lang)}</span>
        <strong>{h.change ? t("ev_" + h.change) : states[h.state]}</strong>
        <span className="help">{h.http ? "HTTP " + h.http : ""}</span>
      </li>)}
    </ol>}
    {p.price_range && <div className="border-t pt-2" style={{borderColor:"var(--line)"}}>
      <strong>{tr("Precio en stock · 30 días", "In-stock price · 30 days")}</strong>
      <p>{tr("Mínimo", "Low")} {money(p.price_range.low, p.price_range.currency, lang)} · {tr("Máximo", "High")} {money(p.price_range.high, p.price_range.currency, lang)}
        {" · "}{p.price_range.samples} {tr("lecturas", "readings")}</p>
    </div>}
    <p className="help">{tr("Estos avisos son independientes de los de precio y stock. Una ficha publicada puede estar agotada.",
      "Page alerts are separate from stock and price alerts. A published product may be sold out.")}</p>
    <a className="btn btn-sm" href="#/pages">{tr("Todas las fichas", "All pages")}</a>
  </section>;
}

export default function Pages() {
  const { t, lang, route, refreshDash, notify } = useApp();
  const { tr, states, modes } = words(lang);
  const [busy, run] = useBusy();
  const [q, setQ] = useState("");
  const [filter, setFilter] = useState({ query: "", state: "", offset: 0, changes_only: false });
  const [url, setUrl] = useState(route.query.get("url") || "");
  const [alerts, setAlerts] = useState("appearance");
  const size = 25;
  const { data, error, reload, loading } = useLoad(() => api.call("page_status", { ...filter, limit: size }), [filter]);
  useEffect(() => {
    const timer = setTimeout(() => setFilter(prev => prev.query === q ? prev : { ...prev, query: q, offset: 0 }), 250);
    return () => clearTimeout(timer);
  }, [q]);
  const save = event => {
    event.preventDefault();
    run("save", async () => {
      const result = await api.call("page_track", { url: url.trim(), alerts, label: url.trim() === route.query.get("url") ? route.query.get("title") || "" : "" });
      notify(result.paused ? tr("Ficha guardada. Sigue en pausa.", "Page saved. Still paused.") : tr("Ficha guardada", "Page saved"));
      refreshDash();
      window.location.hash = "#/target/" + result.target_id;
    });
  };
  const set = patch => setFilter(prev => ({ ...prev, offset: 0, ...patch }));
  return <div className="space-y-4">
    <header className="flex flex-wrap items-center gap-3">
      <h1 className="mr-auto">{tr("Fichas vigiladas", "Tracked pages")}</h1>
      <a className="btn" href="#/compare">{tr("Comparar ofertas", "Compare offers")}</a>
      <button className="btn" onClick={reload}>{tr("Actualizar", "Refresh")}</button>
    </header>
    <form className="panel space-y-2" onSubmit={save}>
      <div className="flex flex-wrap items-end gap-3">
        <Field label={tr("Enlace de la ficha", "Product page URL")} className="grow basis-64">
          <input required name="page-url" type="url" maxLength={2000} className="field" placeholder="https://…" value={url} onChange={e => setUrl(e.target.value)} />
        </Field>
        <Field label={tr("Avisos de la ficha", "Page alerts")}>
          <select className="field" name="page-alerts" value={alerts} onChange={e => setAlerts(e.target.value)}>{options(modes)}</select>
        </Field>
        <button className="btn btn-primary" type="submit" disabled={!url.trim() || busy.save}>{busy.save ? "…" : tr("Vigilar ficha", "Track page")}</button>
      </div>
      <p className="help">{tr("Pega un enlace incluso antes del lanzamiento. Si es nuevo, se vigilarán también el precio y el stock cada 30 minutos. Si ya existe, solo se cambiarán sus avisos de ficha.",
        "Paste a link even before launch. New links also get stock and price checks every 30 minutes. Existing links only change page alerts.")}</p>
    </form>
    <div className="flex flex-wrap items-end gap-3">
      <Field label={tr("Producto o tienda", "Product or shop")} className="grow">
        <input className="field" type="search" name="page-query" maxLength={200} value={q} onChange={e => setQ(e.target.value)} />
      </Field>
      <Field label={tr("Estado de la ficha", "Page status")}>
        <select className="field" name="page-state" value={filter.state} onChange={e => set({ state: e.target.value })}>
          <option value="">{tr("Todos", "All")}</option>{options(states)}
        </select>
      </Field>
      <label className="flex items-center gap-2 pb-1"><input type="checkbox" checked={filter.changes_only} onChange={e => set({ changes_only: e.target.checked })} />
        {tr("Solo con cambios", "Changes only")}</label>
    </div>
    <p className="help">{tr("Una retirada requiere dos lecturas independientes. Un bloqueo o un fallo de red deja la página sin confirmar.",
      "Removal requires two separate readings. A block or network failure leaves the page unconfirmed.")}</p>
    <ErrorBox error={error} />
    {!error && <h2 aria-live="polite">{loading ? tr("Consultando…", "Loading…") : data?.total === 1 ? tr("1 ficha", "1 page") : data?.total + tr(" fichas", " pages")}</h2>}
    {data && !loading && !error && <>
      <div className="divide-y" style={{ "--tw-divide-opacity": 0.1 }}>
        {data.pages.map(p => <div key={p.target_id} className="grid items-center gap-2 py-3 lg:grid-cols-[minmax(0,1.8fr)_minmax(0,1fr)_minmax(0,1fr)]" style={{borderColor:"var(--line)"}}>
          <div className="min-w-0">
            <a className="font-semibold break-words" href={"#/target/" + p.target_id}>{p.title}</a>
            <div className="mt-1 flex flex-wrap items-center gap-2">
              <ExtLink className="help" href={p.url}>{p.store} ↗</ExtLink><StatePill state={p.stock} />
            </div>
          </div>
          <div>
            <PageBadge page={p} />
            <p className="help">{p.history?.[0]?.change ? t("ev_" + p.history[0].change) + " · " + clock(p.since, lang)
              : p.checked ? tr("Lectura ", "Checked ") + clock(p.checked, lang) : tr("Pendiente de lectura", "Awaiting check")}</p>
          </div>
          <div>{modes[p.alerts]}
            {!p.paused && p.next_check && <p className="help">{tr("Próxima ", "Next ") + clock(p.next_check, lang)}</p>}
          </div>
        </div>)}
      </div>
      {(data.total > size || filter.offset > 0) && <div className="flex items-center justify-center gap-3">
        <button className="btn" disabled={!filter.offset} onClick={() => set({offset: filter.offset - size})}>{tr("Anterior", "Previous")}</button>
        {filter.offset / size + 1} / {Math.ceil(data.total / size)}
        <button className="btn" disabled={filter.offset + size >= data.total} onClick={() => set({offset: filter.offset + size})}>{tr("Siguiente", "Next")}</button>
      </div>}
    </>}
  </div>;
}
