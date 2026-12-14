import React, { useState } from "react";
import { api } from "../api.js";
import { DomainFields, DomainSummary, domainOptions } from "./Domains.jsx";
import { ErrorBox, ExtLink } from "../components/ui.jsx";

export function WebTable({t,rules={}}){
  const [busy,wait]=useState(false),[error,warn]=useState(null),[report,set]=useState(null);
  const [detail,show]=useState(null),[pin,keep]=useState(null);
  const [format,select]=useState("csv");
  const scoped=Object.keys(rules).length>0;
  async function load(args){
    wait(true);warn(null);show(null);
    try {
      const result=await api.call("web_table",args);
      const {separator,json_pointer,...rest}=args;
      const request={...rest,snapshot:result.snapshot};
      keep({url:args.url,snapshot:result.snapshot});
      set({...result,request});
    } catch(e){warn(e);} finally {wait(false);}
  }
  function submit(e){
    e.preventDefault();
    const f=new FormData(e.target);
    const args={url:f.get("data_url").trim(),header:f.has("header"),...(scoped?rules:domainOptions(f))};
    if(pin&&pin.url===args.url) args.snapshot=pin.snapshot;
    else {
      args.separator=f.get("separator");
      if(args.separator==="json"&&f.get("json_pointer")) args.json_pointer=f.get("json_pointer");
    }
    if(f.get("measure_column")) args.measure_column=Number(f.get("measure_column"));
    if(f.get("filter_column")){
      args.filter_column=Number(f.get("filter_column"));
      args.equals=f.get("equals");
    }else if(f.get("equals")){
      warn(new Error(t("Indica la columna para filtrar.","Specify a filter column.")));
      return;
    }
    load(args);
  }
  async function check(row){
    wait(true);show(null);warn(null);
    const {url,snapshot,text_sha256,request}=report;
    try {
      show(await api.call("web_citation",{url,snapshot,text_sha256,start:row.start,end:row.end,text:row.text,
        context_chars:0,include_domains:request.include_domains,exclude_domains:request.exclude_domains}));
    } catch(e){warn(e);} finally {wait(false);}
  }
  const stat=report?.statistics;
  const number=(name,label)=><label>{label}<input className="field" type="number" min="1" max="100000" name={name}/></label>;
  return <details className="ss-evidence panel space-y-3">
    <summary className="cursor-pointer font-semibold">{t("Consultar una tabla CSV, TSV o JSON","Query a CSV, TSV or JSON table")}</summary>
    <form onSubmit={submit} onChange={e=>{
      set(null);show(null);warn(null);
      if(["data_url","separator","json_pointer"].includes(e.target.name)) keep(null);
    }}>
      <fieldset disabled={busy} className="space-y-2">
        <label>{t("Archivo público HTTPS","Public HTTPS file")}<input type="url" required name="data_url" className="field" maxLength={1500} placeholder="https://…"/></label>
        <label>{t("Formato","Format")}<select className="field" name="separator" value={format} onChange={e=>select(e.target.value)}>
          <option value="csv">{t("Coma","Comma")}</option><option value="semicolon">{t("Punto y coma","Semicolon")}</option>
          <option value="tsv">{t("Tabulador","Tab")}</option><option value="json">JSON</option></select></label>
        {format==="json"&&<>
          <label>{t("Ruta JSON Pointer (opcional)","JSON Pointer (optional)")}<input className="field" name="json_pointer" maxLength={512} placeholder="/items"/></label>
          <p className="help">{t('Lista de objetos, en la raíz si dejas la ruta vacía. Se excluye la cabecera ordenada. Al filtrar usa comillas para el texto, por ejemplo "ES". Un campo ausente queda en blanco.','Array of objects at the selected path or root. Sorted headers are excluded. Filter strings with quotes, e.g. "ES". Missing fields are blank.')}</p>
        </>}
        <label hidden={format==="json"} className={format==="json"?"":"ss-check"}><input disabled={format==="json"} type="checkbox" name="header"/>{t("La primera fila es la cabecera","Use the first row as the header")}</label>
        {scoped?<DomainSummary rules={rules} t={t}/>:<DomainFields t={t}/>}
        <p className="help">{t("Columnas desde 1. Para calcular, usa números con punto decimal. Para filtrar, el texto debe coincidir exactamente.","Columns start at 1. Use decimal points for calculations and exact text for filtering.")}</p>
        <div className="ss-pair">
          {number("measure_column",t("Columna numérica opcional","Optional numeric column"))}
          {number("filter_column",t("Columna de filtro opcional","Optional filter column"))}
        </div>
        <label>{t("Texto del filtro","Filter text")}<input className="field" name="equals" maxLength={300}/></label>
        <div className="ss-actions">
          <button className="btn">{busy?t("Comprobando…","Checking…"):pin?t("Consultar la misma captura","Query the same snapshot"):t("Leer tabla","Read table")}</button>
          {pin&&<button type="button" className="btn" onClick={()=>{keep(null);set(null);show(null);warn(null)}}>{t("Soltar captura","Release snapshot")}</button>}
        </div>
      </fieldset>
    </form>
    <ErrorBox error={error}/>
    {report&&<section aria-live="polite" className="min-w-0 space-y-2">
      {report.document_format==="json"&&<p className="break-all">JSON · {report.json_pointer||t("raíz","root")}</p>}
      <strong>{report.matched} {t("coincidencias","matches")} · {report.count} {t("filas en el archivo","file rows")} · {report.columns} {t("columnas","columns")}</strong>
      <p><ExtLink href={report.url}>{t("Fuente","Source")} ↗</ExtLink> <small>SHA-256 · {report.file_sha256}</small></p>
      {stat&&<div className="space-y-2">
        <p>{t("Suma","Sum")} {stat.sum} · {t("Media","Mean")} {stat.mean}</p>
        <div className="ss-actions">{["minimum","maximum"].map(key=>
          <button disabled={busy} key={key} className="btn" onClick={()=>load({...report.request,offset:stat[key].offset,column:stat.column})}>
            {key==="minimum"?t("Mínimo","Minimum"):t("Máximo","Maximum")} {stat[key].value} · {t("fila","row")} {stat[key].number}
          </button>)}</div>
      </div>}
      <div style={{overflow:"auto",maxHeight:"54vh"}}>
        <table className="text-sm"><thead><tr><th>{t("Registro","Record")}</th>
          {Array.from({length:Math.min(12,report.columns-report.first_column+1)},(_,i)=>
            <th className="p-2" key={i}>{report.first_column+i} {report.header[i]}</th>)}
        </tr></thead><tbody>
          {report.rows.map(r=><tr key={r.number}>
            <th scope="row">{r.number} {r.text&&<button disabled={busy} className="btn" onClick={()=>check(r)}>{t("Cotejar","Verify")}</button>}</th>
            {r.cells.map((v,i)=><td key={i} className="p-2" style={{whiteSpace:"pre-wrap",minWidth:"6rem"}}>
              {v}{r.truncated_columns.includes(i+report.first_column)&&"…"}</td>)}
          </tr>)}
        </tbody></table>
      </div>
      <div className="ss-actions">
        {(report.offset>0||report.first_column>1)&&<button disabled={busy} className="btn" onClick={()=>load({...report.request,offset:0,column:1})}>{t("Inicio","Start")}</button>}
        {report.next_offset!=null&&<button disabled={busy} className="btn" onClick={()=>load({...report.request,offset:report.next_offset})}>{t("Más filas","More rows")}</button>}
        {report.next_column!=null&&<button disabled={busy} className="btn" onClick={()=>load({...report.request,column:report.next_column})}>{t("Más columnas","More columns")}</button>}
      </div>
      {detail?.verified&&<div><strong>{t("Registro cotejado","Record checked")} · [{detail.start}, {detail.end})</strong><blockquote>{detail.text}</blockquote></div>}
    </section>}
  </details>;
}
