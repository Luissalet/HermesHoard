import React, { useEffect } from "react";

// «Related across the family»: the shared <hoard-related> element, served by this module's own server under the
// module's address. The server builds the question from the stored record (what was bought and the shop; a trip's title and destination), so the page sends nothing
// but the record's address; the scope is fixed by the server too.
// Runtime addresses kept out of the bundler's reach (they are served by the app, not built).
const BASE = import.meta.env.BASE_URL.replace(/\/+$/, "");
const ENDPOINT = [BASE, "api", "family", "related"].join("/");
const ELEMENT_SRC = ENDPOINT + ".js";
let loading = null;
export function loadRelatedElement() {
  if (!loading) loading = import(/* @vite-ignore */ ELEMENT_SRC).catch(() => { loading = null; });
  return loading;
}

export const familyUri = (kind, id) => `hoard://hermes/${kind}/${encodeURIComponent(id)}`;

export default function FamilyRelated({ kind, id, title, lang }) {
  useEffect(() => { loadRelatedElement(); }, []);
  return <hoard-related uri={familyUri(kind, id)} item-title={title || ""} endpoint={ENDPOINT} lang={lang === "en" ? "en" : "es"} limit="6" />;
}