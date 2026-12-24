// A trip file inside the app: a boarding pass shows at full width, with no network and without the screen turning off.
import React, { useEffect, useRef, useState } from "react";
import { createPortal } from "react-dom";
import { useApp } from "../context.js";

const COPY = {
  es: { close: "Cerrar", open: "Abrir en otra ventana", share: "Compartir", missing: "Este archivo no se ha guardado en este dispositivo", none: "Este archivo no se puede enseñar aquí.", zoom: "Ampliar o reducir" },
  en: { close: "Close", open: "Open in another window", share: "Share", missing: "This file was not kept on this device", none: "This file cannot be shown here.", zoom: "Zoom in or out" },
};

function Page({ src, name, copy, onZoom }) {
  const [failed, setFailed] = useState(false);
  if (failed) return <p className="help">{copy.missing}</p>;
  return <button type="button" className="file-page" title={copy.zoom} onClick={onZoom}><img src={src} alt={name} onError={() => setFailed(true)} /></button>;
}

export default function FileViewer({ file, onClose }) {
  const { lang } = useApp();
  const copy = COPY[lang === "en" ? "en" : "es"];
  const [big, setBig] = useState(false);
  const closeRef = useRef(null);
  const done = useRef(onClose);
  done.current = onClose;
  const leave = () => (history.state?.hermesFile ? history.back() : done.current());
  useEffect(() => {
    const before = document.activeElement;
    const back = () => done.current();
    const keys = (e) => { if (e.key === "Escape") { e.stopPropagation(); leave(); } };
    let lock = null, gone = false;
    history.pushState({ hermesFile: true }, "");          // the back gesture of the phone closes the file, not the trip
    window.addEventListener("popstate", back);
    window.addEventListener("keydown", keys, true);
    closeRef.current?.focus();
    navigator.wakeLock?.request("screen").then((l) => { if (gone) l.release(); else lock = l; }).catch(() => {});
    return () => {
      gone = true;
      window.removeEventListener("popstate", back);
      window.removeEventListener("keydown", keys, true);
      lock?.release().catch(() => {});
      before?.focus?.();
    };
  }, []); // eslint-disable-line react-hooks/exhaustive-deps
  const image = file.mime.startsWith("image/");
  const pages = image ? [file.url] : Array.from({ length: file.pages || 0 }, (_, n) => `${file.url}/page/${n}`);
  const share = async () => {
    try {
      const blob = await (await fetch(file.url)).blob();
      const data = { files: [new File([blob], file.name, { type: file.mime })] };
      if (navigator.canShare(data)) await navigator.share(data);
    } catch { /* the person closed the sheet */ }
  };
  return createPortal(
    <div className={`file-viewer${big ? " file-big" : ""}`} role="dialog" aria-modal="true" aria-label={file.name}>
      <header>
        <h2 className="trunc">{file.name}</h2>
        <a className="btn btn-sm" href={file.url} target="_blank" rel="noopener">{copy.open}</a>
        {navigator.canShare && <button type="button" className="btn btn-sm" onClick={share}>{copy.share}</button>}
        <button type="button" ref={closeRef} className="btn btn-sm" onClick={leave}>{copy.close}</button>
      </header>
      <div className="file-pages">
        {pages.map((src, n) => <Page key={src} src={src} name={pages.length > 1 ? `${file.name}, ${n + 1}` : file.name} copy={copy} onZoom={() => setBig(!big)} />)}
        {!pages.length && (file.mime.startsWith("text/") ? <iframe src={file.url} title={file.name} /> : <p className="help">{copy.none}</p>)}
      </div>
    </div>,
    document.body,
  );
}
