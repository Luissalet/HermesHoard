import React, { useState } from "react";
import { api, errorText } from "../api.js";
import { ExtLink, Field } from "../components/ui.jsx";

const reasons = {
  shipping_and_protection_pending: ["Faltan envío y protección", "Shipping and protection missing"],
  shipping_pending: ["Faltan portes", "Shipping pending"],
  product_http_403: ["Acceso restringido", "Access restricted"],
  http_404: ["Página no encontrada", "Page not found"],
  product_http_404: ["Página no encontrada", "Page not found"],
  different_shop: ["Redirección a otra tienda", "Redirect to another shop"],
  magellan_unavailable: ["Motor no disponible", "Engine unavailable"],
  language_unconfirmed: ["Idioma pendiente", "Language not confirmed"],
  wrong_language: ["Otro idioma", "Different language"],
  ambiguous_language: ["Varios idiomas posibles", "Ambiguous language"],
  wrong_product: ["Otra edición o producto", "Different product or edition"],
  sold_out: ["Agotado", "Sold out"],
  out_of_stock: ["Agotado", "Sold out"],
  no_delivery: ["No envía al destino", "Cannot deliver here"],
  check_currency_tax_or_cart: ["Revisar moneda e impuestos", "Check currency and taxes"],
  select_variant: ["Elige una variante", "Select variant"],
  incomplete_cart: ["Carrito sin verificar", "Unverified cart"],
};
export function Delivery({ query, tr, language }) {
  const [results,setResults] = useState(null);
  const [busy,setBusy] = useState(false);
  const [err,setErr] = useState("");
  const money = n => new Intl.NumberFormat(tr("es-ES","en-IE"), {style:"currency",currency:"EUR"}).format(n);
  async function submit(event) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    const urls = form.get("urls").split(/\s+/).filter(Boolean);
    const args = {query, urls, postcode:form.get("postcode"), province:form.get("province"), city:form.get("city"),
      languages:language.toLowerCase().split(/[, /]+/).filter(Boolean), search:!form.has("only"), variant:form.get("variant")};
    if (!args.search && !urls.length) {setErr(tr("Añade un enlace.", "Add a link."));return;}
    setErr("");setResults(null);setBusy(true);
    try {setResults(await api.call("offer_research", args));}
    catch(e) {setErr(errorText(e));}
    finally {setBusy(false);}
  }
  return <details className="panel space-y-3 delivery">
    <summary className="cursor-pointer font-semibold">{tr("Comparar con envío a España", "Compare delivered prices in Spain")}</summary>
    <p className="help">{tr("Usa el producto y los idiomas del buscador. Se consultan precios en euros para una unidad. Las tiendas reciben el destino en cestas temporales sin compra.", "Uses the search product and languages. Shops receive the destination for one unit in EUR, in temporary guest carts without purchase.")}</p>
    <form className="space-y-2" onSubmit={submit}>
      <div className="grid gap-2 sm:grid-cols-3">
        <Field label={tr("Código postal", "Postcode")}><input name="postcode" className="field" pattern="[0-9]{5}" required inputMode="numeric"/></Field>
        <Field label={tr("Provincia", "Province")}><input name="province" className="field" required/></Field>
        <Field label={tr("Municipio", "Town")}><input name="city" className="field"/></Field>
      </div>
      <details>
        <summary className="cursor-pointer">{tr("Añadir enlaces o elegir variante", "Add links or choose a variant")}</summary>
        <Field label={tr("Un enlace por línea", "One link per line")}><textarea name="urls" className="field"/></Field>
        <label><input name="only" type="checkbox"/> {tr("Comprobar solo estos enlaces", "Only check these links")}</label>
        <Field label={tr("ID de variante para un único enlace", "Variant ID for a single link")}><input name="variant" className="field"/></Field>
      </details>
      <button className="btn" disabled={busy || query.length<2}>{busy ? tr("Comprobando tiendas y transporte…","Checking shops and shipping…") : tr("Investigar precios con envío","Find delivered prices")}</button>
    </form>
    {err && <p role="alert">{err}</p>}
    {results && <div aria-live="polite" className="space-y-2">
      <h3>{results.best ? tr("Menor total comprobado","Lowest verified total")+" · "+money(results.best.total) : tr("Sin total confirmado","No confirmed total")}</h3>
      <p className="help">{results.destination.postcode} · {results.names.join(" / ")} · {results.checked} / {results.candidate_count} {tr("enlaces revisados","listings checked")}</p>
      {results.offers.map(row=><article key={row.url} className="compare-lead space-y-1">
        <ExtLink href={row.url} className="font-semibold">{new URL(row.url).hostname} · {row.title || row.url} ↗</ExtLink>
        {row.state==="quoted" ? <div>{money(row.price)} + {money(row.shipping)} {row.fees>0 && "+ "+money(row.fees)} = <strong>{money(row.total)}</strong> · {row.method}</div> :
          <div>{row.state==="excluded"?tr("Descartado","Excluded"):tr("Pendiente","Pending")} · {reasons[row.reason]?tr(...reasons[row.reason]):row.reason}
            {!row.cart && row.observed_price && row.currency==="EUR" ? " · "+money(row.observed_price)+tr(" sin portes"," before shipping") : ""}
            {row.extra_cost_to_tie && " · "+tr("Margen hasta igualar el mejor total","Room to match best total")+" "+money(row.extra_cost_to_tie)}</div>}
        {row.cart && <div>{tr("Carrito sin clasificar", "Unranked cart")} · {money(row.cart.price)} + {money(row.cart.shipping)} + {money(row.cart.fees)} = {money(row.cart.total)}</div>}
        {row.variants?.map(v=><p key={v.id}>{v.name} · {v.id}</p>)}
        {row.source.startsWith("https://") && <small><ExtLink href={row.source}>{tr("Comparador de origen", "Price index")} ↗</ExtLink> · </small>}
        <small>{row.languages?.join(", ")} {row.language_source && <ExtLink href={row.language_source}>{tr("Ver idioma","Language evidence")} ↗</ExtLink>} {row.checked_at && new Date(row.checked_at).toLocaleString()}</small>
      </article>)}
      <details><summary>{tr("Consultas y cobertura","Searches and coverage")}</summary>
        {results.searches.map((s,i)=><p key={i}>{s.query} · {s.count} {s.error || Object.keys(s.errors||{}).join(", ")}</p>)}
        {results.issues.map((s,i)=><p key={i}>{s}</p>)}
        {results.remaining.map(url=><div key={url}><ExtLink href={url}>{url}</ExtLink></div>)}
      </details>
    </div>}
  </details>;
}
