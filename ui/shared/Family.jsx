import React, { useEffect, useRef, useState } from "react";
import "./family.css";

const BASE = import.meta.env.BASE_URL.replace(/\/+$/, "");
const FAMILY = BASE + "/api/family";
const RELATED = FAMILY + "/related";
const OPEN = FAMILY + "/open";
const TAG = "hermes-related";
const HEADINGS = {
  es: { jump: "Relacionado", arrival: "Abierto desde la familia", missing: "Este elemento ya no está",
    copy: "Copiar dirección", copied: "Dirección copiada", copyFailed: "Selecciona la dirección para copiarla.",
    error: "No se ha podido cargar este elemento.", loading: "Cargando ficha…", retry: "Reintentar", list: "Volver a la lista",
    waiting: "Sigue buscando…", stopped: "La memoria central no está en marcha.",
    failed: "La memoria central no ha podido contestar.", private: "Elemento privado: no se consulta la memoria." },
  en: { jump: "Related", arrival: "Opened from the family", missing: "This item is no longer available",
    copy: "Copy address", copied: "Address copied", copyFailed: "Select the address to copy it.",
    error: "This item could not be loaded.", loading: "Loading item…", retry: "Retry", list: "Back to the list",
    waiting: "Still looking…", stopped: "The central memory is not running.",
    failed: "The central memory could not answer.", private: "Private item: the memory is not asked." },
};
const copy = (lang) => HEADINGS[lang] || HEADINGS.es;
export const familyUri = (kind, id) => `hoard://hermes/${kind}/${encodeURIComponent(id)}`;
export const familyRefAddress = ({ uri, locator }) => uri + (locator ? "#" + encodeURIComponent(locator) : "");
export const hasFamilyUri = (text) => String(text || "").includes("hoard://");

export function CopyAddress({ kind, id, lang }) {
  const [state, setState] = useState("");
  const uri = familyUri(kind, id);
  const words = copy(lang);
  async function copyUri() {
    try {
      await navigator.clipboard.writeText(uri);
      setState("copied");
    } catch {
      setState("copyFailed");
    }
  }
  return <div className="inline-flex min-w-0 flex-wrap items-center gap-2">
    <button className="btn btn-sm" type="button" onClick={copyUri}>{words.copy}</button>
    <span className="sr-only" role="status">{state && words[state]}</span>
    {state === "copyFailed" && <input className="field" aria-label={words.copy}
      value={uri} readOnly onFocus={(event) => event.target.select()} />}
  </div>;
}

let linksScript;
let relatedScript;

export function loadFamilyLinks() {
  linksScript ??= import(/* @vite-ignore */ (FAMILY + "/uri-links.js")).catch(() => {
    linksScript = null;
    return null;
  });
  return linksScript;
}

function loadRelatedElement() {
  relatedScript ??= import(/* @vite-ignore */ (RELATED + ".js")).then(({ HoardRelated }) => {
    if (customElements.get(TAG)) return;
    class HermesRelated extends HoardRelated {
      _itemTitle() { return ""; } // The record owner builds the question from the URI.

      _t() {
        const words = copy(this.lang);
        return {
          ...super._t(),
          loading: this.slow ? words.waiting : super._t().loading,
          unavailable: this.data?.reason === "memory_unavailable" ? words.stopped : words.failed,
          private: words.private,
        };
      }

      _setState(state, data) {
        clearTimeout(this.slowTimer);
        this.slow = false;
        super._setState(state, data);
        if (state === "loading") {
          this.slowTimer = setTimeout(() => {
            this.slow = true;
            this._render();
          }, 2000);
        }
      }

      disconnectedCallback() {
        clearTimeout(this.slowTimer);
        super.disconnectedCallback();
      }
    }
    customElements.define(TAG, HermesRelated);
  }).catch(() => {
    relatedScript = null;
    return false;
  });
  return relatedScript;
}

function scrollToItem(node) {
  node.scrollIntoView({
    block: "center",
    behavior: matchMedia("(prefers-reduced-motion: reduce)").matches ? "instant" : "smooth",
  });
  node.focus({ preventScroll: true });
}

export function Arrival({ as: Tag = "header", active, title, lang, children, ...rest }) {
  const ref = useRef(null);
  const [notice, setNotice] = useState("");
  useEffect(() => {
    if (!active) return;
    const node = ref.current;
    const frame = requestAnimationFrame(() => {
      node.setAttribute("data-hoard-arrived", "");
      scrollToItem(node);
      setNotice(`${copy(lang).arrival}: ${title}`);
    });
    const timer = setTimeout(() => node.removeAttribute("data-hoard-arrived"), 4000);
    return () => {
      cancelAnimationFrame(frame);
      clearTimeout(timer);
      node.removeAttribute("data-hoard-arrived");
    };
  // Arrival is once per mounted route, not on data refresh or language change.
  }, [active]);
  return <Tag ref={ref} tabIndex={active ? -1 : undefined} {...rest}>
    {children}
    {active && <span className="sr-only" role="status">{notice}</span>}
  </Tag>;
}

export function DetailStatus({ error, missing, lang, back, reload }) {
  const words = copy(lang);
  if (!error && !missing) return <p className="help" role="status">{words.loading}</p>;
  const gone = missing || error?.status === 404 || error?.code === "not_found";
  return <div className="space-y-3">
    <p className="banner banner-warn" role="alert">{gone ? words.missing : words.error}</p>
    {!gone && <button className="btn btn-sm" type="button" onClick={reload}>{words.retry}</button>}
    {" "}<a className="btn btn-sm" href={back}>{words.list}</a>
  </div>;
}

export function RelatedJump({ lang }) {
  const [count, setCount] = useState(null);
  useEffect(() => {
    const changed = (event) => {
      if (event.target.id === "family-related") setCount(event.target.data?.items?.length ?? null);
    };
    document.addEventListener("hoard-related-state", changed);
    return () => document.removeEventListener("hoard-related-state", changed);
  }, []);
  return <button className="btn btn-sm" type="button" onClick={() => {
    const node = document.getElementById("family-related");
    if (node) scrollToItem(node);
  }}>{copy(lang).jump}{count == null ? "" : ` (${count})`}</button>;
}

export default function FamilyRelated({ kind, id, title, lang, isPrivate = false }) {
  const ref = useRef(null);
  const [loadError, setLoadError] = useState(false);
  useEffect(() => {
    if (loadError) return;
    let active = true;
    loadRelatedElement().then((result) => {
      if (active && result === false) setLoadError(true);
    });
    return () => { active = false; };
  }, [loadError]);
  useEffect(() => {
    const node = ref.current;
    let active = true;
    let dispose;
    Promise.all([loadRelatedElement(), loadFamilyLinks()]).then(([, mod]) => {
      const root = node?.shadowRoot;
      if (!active || !root) return;
      const handle = mod?.enhance(root, { lang, endpoint: OPEN, describe: false, fallback: "tab" });
      // Delegate result links to the same Hub flow as links in read-only text.
      const open = (event) => {
        const anchor = event.target.closest("a[data-uri]");
        if (!anchor || (event.type === "auxclick" && event.button !== 1)) return;
        event.preventDefault();
        event.stopImmediatePropagation();
        anchor.setAttribute("data-hoard-uri", anchor.dataset.uri);
        const hit = node.data?.items?.find((item) => item.uri === anchor.dataset.uri);
        if (hit?.locator) anchor.setAttribute("data-hoard-locator", hit.locator);
        handle?.open(anchor, { tab: event.ctrlKey || event.metaKey || event.button === 1 });
      };
      root.addEventListener("click", open, true);
      root.addEventListener("auxclick", open, true);
      dispose = () => {
        root.removeEventListener("click", open, true);
        root.removeEventListener("auxclick", open, true);
        handle?.disconnect();
      };
    });
    return () => { active = false; dispose?.(); };
  }, [lang, loadError]);
  if (loadError) return <div id="family-related" tabIndex={-1} role="status" className="family-related-section">
    {copy(lang).failed}{" "}<button className="btn-link" type="button" onClick={() => setLoadError(false)}>{copy(lang).retry}</button>
  </div>;
  return <hermes-related ref={ref} id="family-related" class="family-related-section" tabIndex={-1}
    uri={familyUri(kind, id)} item-title={title || ""} endpoint={RELATED} lang={lang} limit="6" data-private={isPrivate ? "" : undefined} />;
}

export function FamilyLinks({ as: Tag = "span", lang, children, ...rest }) {
  const ref = useRef(null);
  useEffect(() => {
    let active = true;
    let handle;
    if (hasFamilyUri(children)) loadFamilyLinks().then((mod) => {
      if (active && ref.current && mod) handle = mod.enhance(ref.current, { lang, endpoint: OPEN });
    });
    return () => { active = false; handle?.disconnect(); };
  }, [children, lang]);
  // The key replaces text nodes that the link enhancer has turned into links.
  return <Tag {...rest}><span ref={ref} key={`${lang}:${children}`}>{children}</span></Tag>;
}
