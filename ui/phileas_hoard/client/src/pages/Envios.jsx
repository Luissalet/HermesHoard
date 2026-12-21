import React, { useEffect, useRef, useState } from "react";
import { api } from "../api.js";
import { useApp } from "../context.js";
import { actionText, AddNumberModal, attentionReason, etaInfo, ReceivedButton, TrackingNumber, useRefresh } from "../components/cards.jsx";
import { useMailScan } from "../components/hooks.js";
import { Busy, ErrorBox, ExtLink, Icon, ICONS, Rel, Section } from "../components/ui.jsx";
import { clock, dayLabel, money } from "../format.js";
import ShipmentCalendar from "../components/ShipmentCalendar.jsx";
import TrackingLookup from "../components/TrackingLookup.jsx";

const wide = "(min-width: 1180px)";

function NewsList({ items, onClear }) {
  const { t, lang } = useApp();
  return (
    <Section id="sec-news" title={t("sec_news")} count={items.length} actions={<button type="button" className="btn btn-sm" onClick={onClear}>{t("mark_seen")}</button>}>
      <ul className="lista">
        {items.map((n) => (
          <li key={n.id} className="fila">
            <a className="fila-que" href={n.shipment_id ? `#/envio/${encodeURIComponent(n.shipment_id)}` : undefined}><b>{n.title}</b>{n.body && <span>{n.body}</span>}</a>
            <span className="help" title={clock(n.ts, lang)}><Rel ts={n.ts} /></span>
          </li>
        ))}
      </ul>
    </Section>
  );
}

function SourcesLine({ dash }) {
  const { t } = useApp();
  const s = dash.sources || {};
  const yn = (v) => (v ? t("yes") : t("no"));
  const browser = s.browser || {};
  return (
    <details className="help">
      <summary>
        {t("foot_mail")}: {dash.mail?.last_scan_ts ? <Rel ts={dash.mail.last_scan_ts} /> : t("never")}
        {dash.mail?.enabled === false && `, ${t("foot_mail_off")}`}
        {dash.mail?.last_error ? <span style={{ color: "var(--danger)" }}>. {dash.mail.last_error}</span> : null}
      </summary>
      <table className="mt-1" style={{ maxWidth: 420 }}><tbody>
        {[["17TRACK", yn(s.track17)], [t("foot_ups_api"), yn(s.ups_api)], [t("foot_dhl_api"), yn(s.dhl_api)], ["Correos", yn(s.correos)],
          [t("foot_browser"), browser.available ? t("available") : `${t("unavailable")}${browser.reason ? ` (${browser.reason})` : ""}`]].map(([name, value]) => <tr key={name}><td>{name}</td><td>{value}</td></tr>)}
      </tbody></table>
    </details>
  );
}

// The chosen parcel beside the list, on a screen with room for it.
function Side({ id }) {
  const { t, lang, dash, refreshDash } = useApp();
  const [data, setData] = useState(null);
  const load = () => api.shipment(id).then(setData).catch(() => setData({ failed: true }));
  useEffect(() => { let on = true; setData(null); api.shipment(id).then((d) => on && setData(d)).catch(() => on && setData({ failed: true })); return () => { on = false; }; }, [id, dash]);
  const s = data?.shipment;
  const [busy, refresh] = useRefresh(s || { id }, async () => { await load(); await refreshDash(); });
  if (!data) return <aside className="env-lado" aria-busy="true"><i className="h-esq" style={{ width: "60%" }} /><i className="h-esq" /></aside>;
  if (!s) return null;
  const eta = etaInfo(s, dash.today, t, lang);
  const facts = [[t("carrier"), s.carrier_name], [t("merchant"), s.merchant], [t("order"), s.order_ref], [t("side_price"), s.price != null ? money(s.price, s.currency, lang) : ""], [t("pickup"), s.pickup_place], [t("pickup_code"), s.pickup_code]].filter(([, v]) => v);
  return (
    <aside className="env-lado" aria-label={s.label}>
      <h2><a href={`#/envio/${encodeURIComponent(s.id)}`}>{s.label || s.item || s.tracking_number}</a></h2>
      <div className="ship-eta">{eta.prefix && <small>{eta.prefix}</small>}{eta.main}{eta.sub && <small>{eta.sub}</small>}</div>
      <div className="flex flex-wrap gap-2">
        <ReceivedButton shipment={s} />
        {s.tracking_url && <ExtLink href={s.tracking_url} className="btn btn-sm">{t("open_tracking")}</ExtLink>}
        <Busy className="btn btn-sm" busy={busy} onClick={refresh}>{t("check_now")}</Busy>
      </div>
      <dl className="datos">{facts.map(([k, v]) => <div key={k}><dt>{k}</dt><dd>{v}</dd></div>)}{s.tracking_number && <div><dt>{t("side_number")}</dt><dd><TrackingNumber shipment={s} /></dd></div>}</dl>
      <ol className="tl">
        {(data.events || []).slice(0, 12).map((e) => <li key={e.id}><div>{e.description}</div><div className="help">{[e.location, clock(e.ts, lang)].filter(Boolean).join(", ")}</div></li>)}
      </ol>
      <a className="btn btn-sm" href={`#/envio/${encodeURIComponent(s.id)}`}>{t("detail")}</a>
    </aside>
  );
}

function Row({ s, chosen, onChoose }) {
  const { t, lang, dash } = useApp();
  const eta = etaInfo(s, dash.today, t, lang);
  const wait = actionText(s, t) || (s.late || ["failed_attempt", "exception", "returned", "available_for_pickup"].includes(s.status) ? attentionReason(s, t) : "");
  const open = (e) => { if (window.matchMedia(wide).matches && !e.ctrlKey && !e.metaKey && e.button === 0) { e.preventDefault(); onChoose(s.id); } };
  return (
    <li className="fila env-fila" aria-selected={chosen || undefined} data-hoard-thing={`hoard://hermes/shipment/${s.id}`} data-hoard-title={s.label}>
      <a className="fila-que" href={`#/envio/${encodeURIComponent(s.id)}`} onClick={open} onDoubleClick={() => { window.location.hash = `#/envio/${encodeURIComponent(s.id)}`; }}>
        <b>{s.label || s.item || s.tracking_number}</b><span>{[s.merchant, s.carrier_name].filter(Boolean).join(", ")}</span>
      </a>
      <span className="env-estado" title={wait || undefined} style={wait ? { color: "var(--danger)" } : undefined}>{wait || [s.status_label, s.last_location].filter(Boolean).join(", ")}</span>
      <span className="fila-lado"><b style={s.late ? { color: "var(--danger)" } : undefined}>{eta.main}</b>{eta.sub && !wait && <small>{eta.sub}</small>}</span>
      <ReceivedButton shipment={s} className="btn btn-sm env-boton" />
    </li>
  );
}

export default function Envios() {
  const { t, dash, dashError, refreshDash, notify, toastError } = useApp();
  const [adding, setAdding] = useState(false);
  const [calendarOpen, setCalendarOpen] = useState(false);
  const [lookupOpen, setLookupOpen] = useState(false);
  const [view, setView] = useState(() => {
    try {
      const selected = sessionStorage.getItem("hermes-shipment-view");
      if (selected === "today" || selected === "attention") return selected;
    } catch { /* The list can be used without storage. */ }
    return "all";
  });
  useEffect(() => {
    try { sessionStorage.setItem("hermes-shipment-view", view); } catch { /* Keep using the selected view while the list is open. */ }
  }, [view]);
  const [chosen, setChosen] = useState("");
  const [room, setRoom] = useState(() => window.matchMedia(wide).matches);
  useEffect(() => {
    const media = window.matchMedia(wide);
    const change = () => setRoom(media.matches);
    media.addEventListener("change", change);
    return () => media.removeEventListener("change", change);
  }, []);
  const [reconciling, setReconciling] = useState(false);
  const reconcile = async () => {
    setReconciling(true);
    try {
      await api.call("mail_scan", { since_days: 120, reprocess: true });
      await refreshDash();
      notify(t("reconciliation_done"));
    } catch (error) { toastError(error); }
    finally { setReconciling(false); }
  };
  const [scanning, scan] = useMailScan();
  const [newsShown, setNewsShown] = useState([]);
  const visited = useRef(false);

  // Keep the news visible while this page is open, even after they are marked as seen on the server.
  useEffect(() => {
    if (!dash?.news?.length) return;
    setNewsShown((old) => {
      const seen = new Set(old.map((n) => n.id));
      const add = dash.news.filter((n) => !seen.has(n.id));
      return add.length ? [...add, ...old] : old;
    });
  }, [dash]);
  useEffect(() => {
    if (!dash || visited.current) return undefined;
    visited.current = true;
    const timer = setTimeout(() => { api.visit().then(() => {}).catch(() => {}); }, 4000);
    return () => clearTimeout(timer);
  }, [dash]);

  if (!dash) return dashError ? <ErrorBox error={dashError} /> : <ul className="lista" aria-busy="true">{[1, 2, 3, 4, 5].map((n) => <li key={n} className="fila"><i className="h-esq" style={{ width: "55%" }} /></li>)}</ul>;

  const active = dash.active || [];
  const actions = dash.action_required || [];
  // what has to be done goes first in every view
  const first = (rows) => { const ids = new Set(actions.map((s) => s.id)); return [...actions.filter((s) => rows.some((r) => r.id === s.id)), ...rows.filter((s) => !ids.has(s.id))]; };
  const waiting = first([...new Map([...actions, ...(dash.attention || [])].map((s) => [s.id, s])).values()]);
  const review = dash.counts?.mails_review || 0;
  const hasHistory = !!(dash.counts?.delivered || dash.counts?.history || dash.counts?.archived);
  const visible = view === "today" ? first(dash.today_list || []) : view === "attention" ? waiting : first(active);
  const activeIds = new Set(active.map((s) => s.id));
  const side = room && visible.length > 0 ? (visible.some((s) => s.id === chosen) ? chosen : visible[0].id) : "";
  const news = newsShown.filter((n) => !n.shipment_id || activeIds.has(n.shipment_id));
  const delivered = (dash.delivered || []).length;

  return (
    <div className={side ? "env env-dos" : "env"}>
      <div className="space-y-4 min-w-0">
        <header className="cab">
          <div className="h-seg" role="group" aria-label={t("filter")}>
            {[["all", t("filter_all"), active.length], ["today", t("sec_today"), (dash.today_list || []).length], ["attention", t("sec_attention"), waiting.length]].map(([key, label, count]) => (
              <button type="button" key={key} aria-pressed={view === key} onClick={() => setView(key)}>{label} <small>{count}</small></button>
            ))}
          </div>
          <span className="flex-1" />
          <button type="button" className="btn btn-primary" onClick={() => setAdding(true)}><Icon d={ICONS.plus} size={15} />{t("add_number")}</button>
          <Busy className="btn" busy={scanning} onClick={() => scan()}>{t("read_mail_now")}</Busy>
          <button type="button" className="btn" aria-pressed={lookupOpen} onClick={() => setLookupOpen(!lookupOpen)}>{t("tracking_lookup")}</button>
          <button type="button" className="btn" aria-pressed={calendarOpen} onClick={() => setCalendarOpen(!calendarOpen)}>{t("shipment_calendar")}</button>
        </header>

        {review > 0 && <div className="banner banner-warn" role="status">{t("review_banner", { n: review })} <a href="#/correo">{t("review_go")}</a></div>}
        {calendarOpen && <ShipmentCalendar onClose={() => setCalendarOpen(false)} />}
        <TrackingLookup open={lookupOpen} onClose={() => setLookupOpen(false)} />

        {!active.length ? (
          <div className="h-vacio">
            <b>{t(hasHistory ? "no_active_title" : "empty_title")}</b>
            <span>{t(hasHistory ? "no_active_body" : "empty_body")}</span>
            <div className="flex flex-wrap gap-2">{hasHistory && <a className="btn" href="#/historial">{t("see_history")}</a>}<a className="btn" href="#/ajustes">{t("nav_settings")}</a></div>
          </div>
        ) : visible.length ? <ul className="lista">{visible.map((s) => <Row key={s.id} s={s} chosen={s.id === side} onChoose={setChosen} />)}</ul> : <p className="help">{t("history_empty")}</p>}

        {news.length > 0 && <NewsList items={news} onClear={async () => { await api.visit(); setNewsShown([]); await refreshDash(); }} />}

        <div className="cab">
          <a href="#/historial" className="btn btn-sm">{t("see_history")}{delivered ? ` (${delivered})` : ""}</a>
          <Busy className="btn btn-sm" busy={reconciling} onClick={reconcile}>{t("reconcile_deliveries")}</Busy>
          <SourcesLine dash={dash} />
        </div>
      </div>
      {side && <Side id={side} />}
      {adding && <AddNumberModal onClose={() => setAdding(false)} />}
    </div>
  );
}
