import React from "react";

export function domainOptions(form) {
  const options = {};
  for (const k of ["include_domains","exclude_domains"]) {
    const raw = form.get(k)?.trim();
    if (raw) options[k] = raw.split(/[,\s]+/).filter(Boolean);
  }
  return options;
}

export function DomainFields({t}) {
  return <div className="space-y-1">
    <div className="ss-pair">
      <label>{t("Solo estos dominios (hasta 6)","Only these domains (up to 6)")}
        <input className="field" name="include_domains" maxLength={1212} placeholder="example.org, example.com"/>
      </label>
      <label>{t("Excluir dominios (hasta 32)","Exclude domains (up to 32)")}
        <input className="field" name="exclude_domains" maxLength={6464} placeholder="blog.example.org"/>
      </label>
    </div>
    <p className="help">{t("Opcional. Separa con comas. Incluye subdominios y da prioridad a las exclusiones. Filtra las fuentes, sin limitar la red.",
        "Optional. Separate with commas. Includes subdomains. Exclusions take priority. Filters sources without limiting network access.")}</p>
  </div>;
}

export function DomainSummary({rules, t}) {
  return <p className="help" style={{overflowWrap:"anywhere"}}>{[
    rules.include_domains && t("Solo","Only")+" · "+rules.include_domains.join(", "),
    rules.exclude_domains && t("Excluir","Exclude")+" · "+rules.exclude_domains.join(", ")
  ].filter(Boolean).join(" / ")}</p>;
}
