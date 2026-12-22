import React, { useEffect, useRef } from "react";
import { clock } from "../format.js";
import PurchaseLineQuantity from "./PurchaseLineQuantity.jsx";

const copy = {
  es: { title: "Recorrido de la línea", plans: "Paquetes previstos", receipts: "Entregas de esta línea",
    package: "Paquete", expected: "Previsto", arrived: "Recibido", pending: "Por recibir",
    noPackage: "Sin paquete", empty: "Esta línea aún no tiene paquetes previstos ni entregas." },
  en: { title: "Line activity", plans: "Expected packages", receipts: "Deliveries for this line",
    package: "Package", expected: "Expected", arrived: "Received", pending: "Still to receive",
    noPackage: "No linked package", empty: "This line has no expected packages or deliveries yet." },
};

export default function PurchaseLineActivity({ line, lang, number, focused, shipment, reload }) {
  const t = copy[lang] || copy.es;
  const { packages, receipts } = line.activity;
  const amount = (quantity, unit = line.unit) => number.format(quantity) + " " + unit;
  const panel = useRef(null);
  useEffect(() => {
    if (focused) panel.current.open = true;
  }, [focused]);
  return <details ref={panel} data-line-activity="">
    <summary className="min-h-11 content-center font-semibold">{t.title}</summary>
    <div className="space-y-2 pb-2 pl-3 border-l" style={{ borderColor: "var(--line)" }}>
      <PurchaseLineQuantity shipment={shipment} line={line} lang={lang} number={number} reload={reload} />
      {!packages.length && !receipts.length && <p className="help">{t.empty}</p>}
      {packages.length > 0 && <div>
        <p className="font-medium">{t.plans}</p>
        <ul className="m-0 list-none space-y-1 p-0">
          {packages.map((entry) => <li key={entry.package.shipment}>
            <a className="btn-link break-words" href={entry.package.url + "&panel=package-plans"}>{entry.package.title || t.package}</a>
            <p className="help">
              {t.expected} {amount(entry.quantity)} · {t.arrived} {amount(entry.received)} · {t.pending} {amount(entry.remaining)}
            </p>
          </li>)}
        </ul>
      </div>}
      {receipts.length > 0 && <div>
        <p className="font-medium">{t.receipts}</p>
        <ul className="m-0 list-none space-y-1 p-0">
          {receipts.map((entry) => <li key={entry.id} className="flex flex-wrap gap-x-2">
            <a className="btn-link" href={entry.url}>
              <time dateTime={entry.received_at}>{clock(Date.parse(entry.received_at) / 1000, lang)}</time>
            </a>
            <span>{amount(entry.quantity, entry.unit)}</span>
            {entry.package
              ? <a className="btn-link break-words" href={entry.package.url}>{entry.package.title || t.package}</a>
              : <span className="help">{t.noPackage}</span>}
          </li>)}
        </ul>
      </div>}
    </div>
  </details>;
}
