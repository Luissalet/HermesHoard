"""The notebook's own page. It installs on a phone by itself, opens without a network and has nothing in it that capture could trip over."""
from __future__ import annotations

from datetime import datetime
from pathlib import Path

from fastapi import Request
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse, Response
from starlette.concurrency import run_in_threadpool

from .store import SUFFIXES, new_id

WEB = Path(__file__).resolve().parent.parent / "web" / "cuaderno"

SHARE = {"action": "/cuaderno/compartir", "method": "POST", "enctype": "multipart/form-data",
         "params": {"title": "title", "text": "text", "url": "url", "files": [{"name": "files", "accept": ["image/*", "audio/*", "video/*", ".heic", ".jpg", ".jpeg", ".png", ".m4a", ".ogg", ".opus", ".mp4"]}]}}
SHORTCUTS = [{"name": "Hacer una foto", "short_name": "Foto", "url": "/cuaderno/?do=foto", "icons": [{"src": "/static/cuaderno/foto-96.png", "sizes": "96x96", "type": "image/png"}]},
             {"name": "Grabar una nota de voz", "short_name": "Voz", "url": "/cuaderno/?do=voz", "icons": [{"src": "/static/cuaderno/voz-96.png", "sizes": "96x96", "type": "image/png"}]},
             {"name": "Escribir", "short_name": "Escribir", "url": "/cuaderno/?do=escribir", "icons": [{"src": "/static/cuaderno/escribir-96.png", "sizes": "96x96", "type": "image/png"}]}]
MANIFEST = {"name": "Cuaderno de viaje", "short_name": "Cuaderno", "id": "/cuaderno/", "start_url": "/cuaderno/", "scope": "/cuaderno/", "display": "standalone", "lang": "es",
            "orientation": "natural", "background_color": "#212120", "theme_color": "#2a2a29",
            "icons": [{"src": "/static/cuaderno/icono-192.png", "sizes": "192x192", "type": "image/png", "purpose": "any"},
                      {"src": "/static/cuaderno/icono-512.png", "sizes": "512x512", "type": "image/png", "purpose": "any"},
                      {"src": "/static/cuaderno/icono-mask-512.png", "sizes": "512x512", "type": "image/png", "purpose": "maskable"}],
            "shortcuts": SHORTCUTS, "share_target": SHARE}


def install(app, journal):
    from .. import shell

    def built(name):
        mark = getattr(app.state, "build", "") or "dev"
        return (WEB / name).read_text(encoding="utf-8").replace("__MARK__", mark).replace('"/static/', f'"/static/v-{mark}/'), mark

    @app.get("/cuaderno")
    async def bare():
        return RedirectResponse("/cuaderno/", status_code=307)

    @app.get("/cuaderno/")
    async def page():
        html, _ = built("index.html")
        return HTMLResponse(html.replace("<!--early-->", shell.EARLY), headers={"Cache-Control": "no-cache"})

    @app.post("/cuaderno/compartir")
    async def shared(request: Request):
        """What a phone shares stays in its own worker, with or without a network. This answers while that worker is not there yet."""
        form, now = await request.form(), datetime.now().astimezone()
        when = {"local": now.strftime("%Y-%m-%dT%H:%M:%S"), "offset": int(now.utcoffset().total_seconds() // 60), "source": "share"}
        kept = lost = 0

        def keep(body, data=b"", mime=""):
            ident = new_id("s")
            journal.store.put_entry(ident, {**when, **body}, trips=journal.trips.all(), lang=journal.trips.lang())
            if data:
                journal.store.add_piece(ident, "original", 0, data, size=len(data), mime=mime, name=body.get("name", ""))
            journal.wake()

        for file in form.getlist("files"):
            if isinstance(file, str):
                continue
            data, mime = await file.read(), (file.content_type or "").split(";")[0].lower()
            if mime in ("", "application/octet-stream"):
                mime = next((m for m, s in SUFFIXES.items() if s == Path(file.filename or "").suffix.lower()), "")
            kind = {"image": "photo", "audio": "voice", "video": "video"}.get(mime.split("/")[0])
            if not kind or not data:
                lost += 1
                continue
            await run_in_threadpool(keep, {"kind": kind, "name": file.filename or ""}, data, mime)
            kept += 1
        words = list(dict.fromkeys(str(form.get(k) or "").strip() for k in ("title", "text", "url")))
        text = "\n".join(w for w in words if w and not any(w != o and w in o for o in words))
        if text and not kept:
            await run_in_threadpool(keep, {"kind": "text", "text": text})
            kept += 1
        return RedirectResponse(f"/cuaderno/?compartido={kept}&repetido=0&fallo={lost}", status_code=303)

    @app.get("/cuaderno/sw.js")
    async def worker():
        text, _ = built("sw.js")
        return Response(text, media_type="application/javascript", headers={"Cache-Control": "no-cache", "Service-Worker-Allowed": "/cuaderno/"})

    @app.get("/cuaderno/manifest.webmanifest")
    async def manifest():
        return JSONResponse(MANIFEST, media_type="application/manifest+json", headers={"Cache-Control": "no-cache"})
