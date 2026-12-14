import React, { useState } from "react";
import { api, errorText } from "../api.js";
import { ExtLink, Field } from "../components/ui.jsx";

const reasons = {
  unverified_listing: ["Ficha sin verificar", "Unverified listing"],
  listing_only: ["Importe de ficha, falta confirmar la cesta", "Listing only, cart unconfirmed"],
  postcode_not_confirmed: ["La tienda no confirmó el código postal", "Postcode not confirmed"],
  check_seller_shipping: ["Falta verificar vendedor o portes", "Check seller or shipping"],
  multiple_prices: ["Varias ofertas, comprueba los requisitos", "Multiple offers, check terms"],
  wrong_accessory: ["Accesorio o repuesto", "Accessory or spare part"],
  wrong_condition: ["Estado distinto del solicitado", "Different condition"],
  condition_unconfirmed: ["Estado sin confirmar", "Condition unconfirmed"],
  wrong_variant: ["Variante distinta de la solicitada", "Different variant"],
  identifier_unconfirmed: ["ISBN sin confirmar", "ISBN unconfirmed"],
  variant_unconfirmed: ["Variante sin confirmar", "Unconfirmed variant"],
  shipping_from: ["Porte mínimo anunciado, falta confirmar destino", "Advertised shipping floor, destination unconfirmed"],
  price_conflict: ["Precios contradictorios", "Conflicting prices"],
  listing_unverified: ["Anuncio sin comprobar", "Unverified listing"],
  seal_unconfirmed: ["Precinto sin confirmar", "Seal not confirmed"],
  incomplete_item: ["Abierto o incompleto", "Opened or incomplete"],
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
  const [original,remember] = useState(null);
  const [busy,setBusy] = useState(false);
  const [err,setErr] = useState("");
  const money = n => new Intl.NumberFormat(tr("es-ES","en-IE"), {style:"currency",currency:"EUR"}).format(n);
  async function submit(event) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    const urls = form.get("urls").split(/\s+/).filter(Boolean);
    const raw=form.get("references").trim();
    const market_references=raw ? raw.split(/\n+/).map(line=>{
      const [observed_on,language,price,url]=line.trim().split(/\s+/);
      return {observed_on,language:language?.toLowerCase(),price_eur:Number(price?.replace(",",".")),url};
    }) : [];
    const args = {query, urls, amazon_catalog:!form.has("only") && form.has("amazon_catalog"), product_paths:!form.has("only") && form.has("product_paths"), expand_stores:!form.has("only") && form.has("expand_stores"), limit:Number(form.get("limit")), market:form.has("market"), market_references, resale:form.has("resale"), gtins:form.get("gtins").trim().split(/[,;\s]+/).filter(Boolean), postcode:form.get("postcode"), province:form.get("province"), city:form.get("city"),
      languages:language.toLowerCase().split(/[, /]+/).filter(Boolean), search:!form.has("only"), variant:form.get("variant")};
    if(form.get("max_total_eur")) args.max_total_eur=Number(form.get("max_total_eur"));
    if (!args.search && !urls.length) {setErr(tr("Añade un enlace.", "Add a link."));return;}
    remember(args);
    setResults(null);
    await loadBatch(args);
  }
  async function loadBatch(args) {
    setErr("");setBusy(true);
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
      <Field label={tr("Máximo con envío y gastos (€)", "Maximum including shipping and fees (€)")}><input type="number" step="0.01" min="0.01" max="1000000" inputMode="decimal" name="max_total_eur" className="field"/></Field>
      <Field label={tr("Ofertas a comprobar por tanda", "Offers to check per batch")}>
        <select className="field" name="limit" defaultValue="10">
          {[3,5,10,20].map(n=><option key={n} value={n}>{n}</option>)}
        </select>
      </Field>
      <label className="flex items-center gap-2"><input name="expand_stores" type="checkbox"/>{tr("Ampliar la búsqueda por modelo y comprobar sitios distintos primero (salvo si solo usas tus enlaces)", "Add short model searches and check different sites first (except in links-only mode)")}</label>
      <label className="flex items-center gap-2"><input name="amazon_catalog" type="checkbox"/>{tr("Buscar el producto en Amazon.es (salvo si solo usas tus enlaces)", "Look up the product on Amazon.es (except in links-only mode)")}</label>
      <label className="flex items-center gap-2"><input name="product_paths" type="checkbox"/>{tr("Buscar fichas por ruta de producto (salvo si solo usas tus enlaces)", "Find product pages by URL path (except in links-only mode)")}</label>
      <label className="flex items-center gap-2"><input name="resale" type="checkbox" defaultChecked/>{tr("Incluir reventa y comprobar protección y estado", "Include resale, buyer fees and condition")}</label>
      <label className="flex items-center gap-2"><input name="market" type="checkbox" defaultChecked/>{tr("Consultar Shopping, recogida, referencias por idioma y eBay si incluyes reventa","Check Shopping, pickup, language prices and eBay when resale is enabled")}</label>
      <details>
        <summary className="cursor-pointer">{tr("Añadir enlaces o elegir variante", "Add links or choose a variant")}</summary>
        <Field label={tr("Códigos EAN o UPC separados por comas", "EAN or UPC codes separated by commas")}><input name="gtins" className="field"/></Field>
        <Field label={tr("Un enlace por línea", "One link per line")}><textarea name="urls" className="field"/></Field>
        <Field label={tr("Referencias opcionales de TCGGO o Cardmarket de hasta dos días. Fecha, idioma, euros y enlace por línea", "Optional TCGGO or Cardmarket references up to two days old. Date, language, EUR and link per line")}><textarea name="references" className="field" placeholder="AAAA-MM-DD en 99,50 https://…"/></Field>
        <label><input name="only" type="checkbox"/> {tr("Comprobar solo estos enlaces", "Only check these links")}</label>
        <Field label={tr("ID de variante para un único enlace", "Variant ID for a single link")}><input name="variant" className="field"/></Field>
      </details>
      <button className="btn" disabled={busy || query.length<2}>{busy ? tr("Comprobando tiendas y transporte…","Checking shops and shipping…") : tr("Investigar precios con envío","Find delivered prices")}</button>
    </form>
    {err && <p role="alert">{err}</p>}
    {results && <div aria-live="polite" className="space-y-2">
      <h3>{results.best ? tr("Menor total comprobado","Lowest verified total")+" · "+money(results.best.total) :(results.over_budget_count||results.below_budget_count)?tr("Sin total confirmado dentro del presupuesto","No verified total within budget"):tr("Sin total confirmado","No confirmed total")}</h3>
      {results.product_criteria&&<ProductCriteria criteria={results.product_criteria} languages={results.languages} tr={tr}/>}
      {results.store_coverage && <p className="help">{tr("Sitios comprobados", "Sites checked")} {results.store_coverage.checked_hosts} / {results.store_coverage.candidate_hosts}{results.store_coverage.expanded && " · "+tr("Candidatos adicionales", "Additional candidates")+" "+results.store_coverage.additional_candidates}</p>}
      {results.store_coverage?.amazon_catalog!=null && <p className="help">{tr("Fichas del catálogo de Amazon.es comprobadas","Amazon.es catalog pages checked")} · {results.store_coverage.checked_amazon} / {results.store_coverage.amazon_catalog} · {tr("Los precios anunciados no confirman el total con envío.","Listed prices cannot confirm the delivered total.")}</p>}
      {results.store_coverage?.product_paths!=null && <p className="help">{tr("Rutas de producto comprobadas","Product paths checked")} · {results.store_coverage.checked_paths} / {results.store_coverage.product_paths} · {tr("La ruta no acredita el producto ni los gastos.","Paths alone cannot confirm the item or charges.")}</p>}
      {results.budget && <p>{tr("Presupuesto con envío", "Delivered budget")} {results.budget.minimum!=null && " ≥ "+money(results.budget.minimum)} {results.budget.amount!=null && (results.budget.inclusive?" ≤ ":" < ")+money(results.budget.amount)}</p>}
      {results.identifier_checks?.map(c=><section className="panel space-y-1 identifier-sources" key={c.code}>
        <strong>{c.kind} · {c.code}</strong>
        <p>{({
          unconfirmed:tr("Sin coincidencias literales comprobadas.","No verified literal matches."),
          terms_missing:tr("El código aparece en fichas cuyos títulos no contienen todos los términos solicitados. Revisa el producto antes de comparar precios.","Pages with this code lack requested title terms. Check the product before comparing prices."),
          terms_present:tr("Los títulos contienen los términos buscados. Comprueba la edición o variante.","Page titles contain the search terms. Check the edition or variant."),
          mixed_titles:tr("Solo algunos títulos contienen todos los términos solicitados.","Only some titles contain all requested terms."),
          code_seen:tr("Código localizado en las fichas.","Code found on product pages.")
        })[c.state]}</p>
        <small>{c.matched_pages} / {c.attempted} {tr("fichas con el código en la dirección y el texto","pages with this code in the URL and text")}</small>
        {c.sources.map(s=><div key={s.url} className="help">
          <ExtLink href={s.url}>{s.title}</ExtLink> · [{s.start}, {s.end}){s.partial && tr(" · lectura parcial"," · partial read")}
        </div>)}
        <small>{tr("Estas referencias no confirman precio ni disponibilidad.","These references do not establish price or stock.")}</small>
      </section>)}
      {!results.identifier_checks?.some(c=>c.kind==="ISBN" && c.matched_pages) && results.issues.includes("isbn_title_match_unconfirmed") && <p>{tr("No se pudo confirmar que el título coincida con el ISBN.", "Could not confirm a match between title and ISBN.")}</p>}
      <p className="help">{results.destination.postcode} · {results.names.join(" / ")}{results.candidate_count>0 && <> · {results.checked} / {results.candidate_count} {tr("ofertas revisadas para envío","delivery offers checked")}</>}</p>
      {results.continuation && original && <div>
        <button type="button" className="btn" disabled={busy}
          onClick={()=>loadBatch({...original,continuation:results.continuation})}>
          {tr("Comprobar más ofertas","Check more offers")} · {results.remaining_count} {tr("pendientes","remaining")}
        </button>
        <p className="help">{tr("Continúa con los datos originales durante diez minutos. Para aplicar cambios inicia otra búsqueda.", "Continue with the original inputs for ten minutes. Start a new search to apply changes.")}</p>
      </div>}
      {results.market?.length>0 && <section className="space-y-2">
        <h4 className="font-semibold">{tr("Recogida y referencias sin envío","Pickup and references before shipping")}</h4>
        {results.market.map((m,i)=><div key={i} className="text-sm break-words">
          {m.url?<ExtLink href={m.url}>{m.provider} ↗</ExtLink>:m.provider}
          {m.state==="indexed" && <div>
            {m.title} · {tr("Desde ", "From ")}{money(m.price)}
            <p>{tr("Precio del índice. Pueden variar la versión, el stock y el envío.", "Indexed price. Variant, stock and shipping can differ.")}</p>
          </div>}
          {m.state==="reference" && <div>
            {m.title} · Cardmarket · {tr("Referencia del ","Price on ")}{m.price_date}
            {m.stale && <strong> · {tr("Referencia antigua","Stale reference")}</strong>}
            <p>{tr("Falta confirmar existencias, estado y envío.","Stock, condition and delivery unconfirmed.")}</p>
          </div>}
          {m.state==="blocked" && tr(" · Acceso restringido"," · Restricted access")}
          {m.provider==="ebay" && <>{m.title && " · "+m.title} · {tr("Comprobar vigencia, modalidad y portes","Check availability, sale type and shipping")}</>}
          {m.state==="unknown" && tr(" · Sin confirmar"," · Unconfirmed")}
          {m.state==="external" && tr(" · Referencia aportada, sin verificar"," · Supplied reference, unverified")}
          {m.web_alternatives>0 && <span> · {m.web_alternatives} {tr("alternativas web","web alternatives")}</span>}
          {m.area && <div>{m.variant||m.title} · {m.sku} · {tr("Recogida inmediata","Immediate pickup")} {m.area.available}/{m.area.checked} {results.destination.province} · {m.area.unknown} {tr("sin confirmar","unknown")} · {m.national.available}/{m.national.checked} {tr("en España","in Spain")}</div>}
          {m.stores?.map((s,j)=><div key={j}>{s.name} · {s.city} {s.price && money(s.price)}</div>)}
          {m.references?.map(r=><span key={r.language}> · {r.market_url?<ExtLink href={r.market_url}>{r.language.toUpperCase()} ↗</ExtLink>:r.language.toUpperCase()} {money(r.price)}{r.max_charges_to_beat!=null && tr(" · Si hay stock, mejora el total con portes y tasas de hasta "," · If available, beats the verified total with shipping and fees up to ")+money(r.max_charges_to_beat)}</span>)}
          {m.items?.map((item,j)=><div key={j}>{item.title} · {money(item.price)}</div>)}
          {(m.checked_at||m.observed_on) && <small> · {m.checked_at && tr("Consultado ","Checked ")}{m.observed_on||new Date(m.checked_at).toLocaleString()}</small>}
        </div>)}
      </section>}
      {results.offers.map(row=><article key={row.url} className="compare-lead space-y-1">
        <ExtLink href={row.url} className="font-semibold">{new URL(row.url).hostname} · {row.title || row.url} ↗</ExtLink>
        {row.within_budget===false && <strong className="block">{row.budget_status==="below"?tr("Por debajo del mínimo", "Below minimum"):tr("Supera el presupuesto", "Over budget")}</strong>}
        {row.state==="quoted" ? <div>{money(row.price)} + {money(row.shipping)} {row.fees>0 && "+ "+money(row.fees)} = <strong>{money(row.total)}</strong> · {row.method}</div> :
          <div>{row.state==="excluded"?tr("Descartado","Excluded"):tr("Pendiente","Pending")} · {reasons[row.reason]?tr(...reasons[row.reason]):row.reason}
            {!row.cart && !row.advertised && !row.with_protection && row.observed_price && row.currency==="EUR" ? " · "+money(row.observed_price)+tr(" sin portes"," before shipping") : ""}
            {row.extra_cost_to_tie && !row.with_protection && " · "+tr("Margen hasta igualar el mejor total","Room to match best total")+" "+money(row.extra_cost_to_tie)}</div>}
        {row.with_protection != null && <>
          <div>{money(row.observed_price)} + {money(row.buyer_fee)} {tr("de protección", "buyer protection")} = {money(row.with_protection)}
            {row.minimum_total != null && <> · {tr("Envío desde", "Shipping from")} {money(row.shipping_from)} · <strong>{tr("Desde", "From")} {money(row.minimum_total)}</strong></>}
          </div>
          {row.extra_cost_to_tie && <p>{tr("Para mejorar el total confirmado, los cargos restantes deben ser inferiores a", "To beat the confirmed total, remaining charges must be below")} {money(row.extra_cost_to_tie)}</p>}
          <p className="help">{[row.listing_age, row.review_count != null && row.review_count+" "+tr("valoraciones","reviews"), row.sealed_claim && tr("Anunciado como sellado","Advertised as sealed"), row.negotiable && tr("Admite ofertas","Offers accepted")].filter(Boolean).join(" · ")}</p>
          {row.condition_warning && <p><strong>{tr("Revisar estado","Check condition")}</strong> · {row.condition_warning}</p>}
        </>}
        {row.advertised && <div>
          <strong>{row.advertised.seller} · {money(row.advertised.price)}</strong> · {row.advertised.availability}
          {row.advertised.delivery && <p>{row.advertised.postcode} · {row.advertised.delivery}</p>}
          {row.advertised.subtotal!=null && <p>{tr("Subtotal anunciado con envío","Advertised subtotal with delivery")} · {money(row.advertised.price)} + {money(row.advertised.shipping)} = {money(row.advertised.subtotal)}</p>}
          <small>{tr("Pueden aplicarse otros cargos. Fuera de la clasificación.", "Other charges may apply. Excluded from the ranking.")}</small>
        </div>}
        {row.price_options?.length>0 && <p>{tr("Precios de ficha sin confirmar", "Unverified page prices")} · {row.price_options.map(money).join(" / ")}</p>}
        {row.cart && <div>{tr("Carrito sin clasificar", "Unranked cart")} · {money(row.cart.price)} + {money(row.cart.shipping)} + {money(row.cart.fees)} = {money(row.cart.total)}</div>}
        {row.variants?.map(v=><p key={v.id}>{v.name} · {v.id}</p>)}
        {row.source.startsWith("https://") && <small><ExtLink href={row.source}>{tr("Fuente del enlace", "Listing source")} ↗</ExtLink> · </small>}
        <small>{row.languages?.join(", ")} {row.language_source && <ExtLink href={row.language_source}>{tr("Ver idioma","Language evidence")} ↗</ExtLink>} {row.checked_at && new Date(row.checked_at).toLocaleString()}</small>
      </article>)}
      <details><summary>{tr("Consultas y cobertura","Searches and coverage")}</summary>
        {results.searches.map((s,i)=><p key={i}>{s.provider && s.provider+" · "}{s.query} · {s.count} {s.error || Object.keys(s.errors||{}).join(", ")}</p>)}
        {results.issues.map((s,i)=><p key={i}>{s}</p>)}
        {results.remaining.map(url=><div key={url}><ExtLink href={url}>{url}</ExtLink></div>)}
      </details>
    </div>}
  </details>;
}

function ProductCriteria({criteria,languages,tr}){
  const values=[
    criteria.base_game&&tr("Juego base","Base game"),
    criteria.whole_beans&&tr("En grano","Whole beans"),
    ...criteria.quantities,
    ...(languages||[]).map(code=>code.toUpperCase())
  ].filter(Boolean);
  return values.length?<p className="help">{tr("Criterios del producto","Product criteria")} · {values.join(" · ")}</p>:null;
}
