import React, { useState } from "react";
import { api } from "../api.js";
import { useApp } from "../context.js";
import { ErrorBox } from "./ui.jsx";

export function Destination() {
  const { lang } = useApp();
  const tr = (es,en) => lang==="en" ? en : es;
  const [results,set] = useState(null), [forecast,show] = useState(null);
  const [busy,wait] = useState(false), [error,warn] = useState(null);
  const number = (v,unit) => v == null ? "—" : v.toLocaleString(lang)+unit;
  async function load(e) {
    e.preventDefault();
    const form=new FormData(e.currentTarget);
    const args=Object.fromEntries([...form].filter(([,v])=>v));
    if(args.place_id) {
      args.place_id=Number(args.place_id);
      if(results.place_language) args.place_language=results.place_language;
      args.country=results.places.find(p=>p.id===args.place_id).country_code;
    } else set(null);
    show(null);wait(true);warn(null);
    try {
      const v=await api.call("travel_destination",args);
      if(args.place_id) show(v); else set(v);
    } catch (e) { warn(e); }
    finally {wait(false);}
  }
  return <details className="panel space-y-3 destination">
    <summary className="cursor-pointer font-semibold">{tr("Consultar el tiempo en destino","Check destination weather")}</summary>
    <p className="help">{tr("Busca solo localidades públicas. Magellan consulta el nombre y la ubicación pública del destino. Las fechas se filtran en Hermes.","Enter only public place names. Magellan looks up the name and public location. Hermes filters dates locally.")}</p>
    <form className="flex flex-wrap gap-2 items-end" onSubmit={load} onChange={()=>{set(null);show(null);warn(null);}}>
      <label className="flex-1 min-w-[140px]">{tr("Localidad","Town")}<input className="field" name="query" minLength="2" maxLength="90" required disabled={busy}/></label>
      <label>{tr("País opcional","Country (optional)")}<input name="country" className="field" placeholder="PT" maxLength="2" pattern="[A-Za-z]{2}" disabled={busy}/></label>
      <label>{tr("Idioma del nombre","Name language")}<input name="place_language" className="field" placeholder="Auto (ja, en…)" size="14" maxLength="2" pattern="[A-Za-z]{2}" disabled={busy}/></label>
      <button className="btn" disabled={busy}>{tr("Buscar destinos","Find destinations")}</button>
    </form>
    {results?.attempts?.length>0 && <p className="help" style={{overflowWrap:"anywhere"}}>{tr("Consultas realizadas","Lookups")} · {results.attempts.map(a=>a.name+" ("+a.language+")").join(" → ")}</p>}
    {results?.state==="empty" && <p role="status">{tr("No se encontraron destinos.","No destinations found.")}</p>}
    {results?.state==="select" && <form onSubmit={load} onChange={()=>{show(null);warn(null);}} className="space-y-2">
      <label>{tr("Elige el lugar","Choose a location")}
        <select name="place_id" className="field" defaultValue="" required disabled={busy}>
          <option value="" disabled>{tr("Seleccionar","Select")}</option>
          {results.places.map(p=><option value={p.id} key={p.id}>{[p.name,p.admin2,p.admin1,p.country,p.feature_code,p.latitude.toFixed(3)+", "+p.longitude.toFixed(3)].filter(Boolean).join(" · ")}</option>)}
        </select>
      </label>
      <p className="help">{tr("Sin fechas se muestran siete días. Con fechas se consultan hasta 16 días desde hoy en el destino. Solo inicio muestra ese día.","Leave dates blank for seven days. With dates the forecast covers up to 16 days from today at the destination. A start date alone selects one day.")}</p>
      <div className="flex flex-wrap gap-2 items-end">
        <label>{tr("Inicio","Start")}<input type="date" name="start_date" className="field" disabled={busy}/></label>
        <label>{tr("Fin","End")}<input type="date" name="end_date" className="field" disabled={busy}/></label>
        <button className="btn btn-primary" disabled={busy}>{tr("Ver previsión","Show forecast")}</button>
      </div>
    </form>}
    {busy&&<p role="status">{tr("Consultando…","Checking…")}</p>}
    <ErrorBox error={error}/>
    {forecast && <div className="space-y-2" aria-live="polite">
      <h3>{forecast.place.name} · {forecast.place.timezone}</h3>
      <p>{forecast.local_time.slice(0,16).replace("T"," · ")} {tr("hora local","local time")}</p>
      <p className={forecast.state==="complete"?"help":"banner banner-warn"}>
        {forecast.state==="outside"?tr("Fechas fuera de la previsión.","Dates outside this forecast."):forecast.state==="partial"?tr("Previsión parcial.","Partial forecast."):tr("Periodo cubierto.","Period covered.")}
        {" "}{forecast.covered_days} / {forecast.requested_days} {tr("días. Disponible","days. Available")} {forecast.available_from} – {forecast.available_to}
      </p>
      {forecast.daily.map(d=><div key={d.date} className="flex flex-wrap gap-2">
        <strong>{d.date}</strong>
        <span>{number(d.low_c," °C")} / {number(d.high_c," °C")}</span>
        <span>{tr("Precipitación","Precipitation")} {number(d.precipitation_probability_max_pct," %")}</span>
        <span>{tr("Viento","Wind")} {number(d.wind_max_kmh," km/h")}</span>
      </div>)}
      <p className="help">{tr("Mínima y máxima, mayor probabilidad horaria de precipitación y viento máximo. El guion indica un dato ausente.","Low and high, highest hourly precipitation probability and maximum wind. A dash means no data.")}</p>
      <a target="_blank" rel="noopener noreferrer" href={forecast.forecast_url}>{tr("Datos del modelo","Model data")} ↗</a>
    </div>}
    <p className="help"><a href="https://open-meteo.com/" target="_blank" rel="noopener noreferrer">Open-Meteo</a> · <a href="https://www.geonames.org/" target="_blank" rel="noopener noreferrer">GeoNames</a> · <a href="https://creativecommons.org/licenses/by/4.0/" target="_blank" rel="noopener noreferrer">CC BY 4.0</a></p>
  </details>
}
