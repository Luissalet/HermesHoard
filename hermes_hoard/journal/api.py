"""The notebook's routes. A phone uses the first three; everything it sends can be sent again without doing harm."""
from __future__ import annotations

from html import escape
from pathlib import Path

from fastapi import Body, Request
from fastapi.responses import FileResponse, HTMLResponse, Response
from starlette.concurrency import run_in_threadpool
from starlette.requests import ClientDisconnect

from .store import DAY, fail

KEEP = {"Cache-Control": "private, max-age=31536000, immutable", "X-Content-Type-Options": "nosniff"}
PIECE_MAX = 16 * 1024 * 1024


def install(app, journal):
    base = "/api/journal"

    @app.get(base + "/state")
    def state(book: str = ""):
        return journal.state(book)

    @app.put(base + "/entries/{ident}")
    def put(ident: str, body: dict = Body(...)):
        entry = journal.store.put_entry(ident, body, trips=journal.trips.all(), lang=journal.trips.lang())
        journal.wake()
        return {"ok": True, "entry": journal.view(entry), "gone": bool(entry["deleted_ts"]), "media": entry["media"],
                "have": {part: journal.store.have(ident, part) for part in ("original", "reduced")}}

    @app.put(base + "/entries/{ident}/media")
    async def piece(request: Request, ident: str, part: str = "original", offset: int = 0, size: int = 0, sha: str = "", type: str = "", name: str = ""):
        if int(request.headers.get("content-length") or 0) > PIECE_MAX:
            fail(413, "piece_too_large")
        data, cut = bytearray(), False
        try:
            async for chunk in request.stream():
                data += chunk
                if len(data) > PIECE_MAX:
                    fail(413, "piece_too_large")
        except ClientDisconnect:                            # the signal went: what did arrive counts
            cut = True
        out = await run_in_threadpool(journal.store.add_piece, ident, part, offset, bytes(data), size=size, sha=sha, mime=type, name=name)
        if cut and not out["complete"]:
            return Response(status_code=499)
        if out["complete"]:
            journal.wake()
        return {"ok": True, **out}

    @app.post(base + "/held")
    def held(body: dict = Body(...)):
        """Which of these is not here any more. A phone keeps what it sent for some days and sends that again."""
        return {"ok": True, "missing": journal.store.missing([str(i)[:64] for i in (body.get("ids") or [])[:500]])}

    @app.get(base + "/days/{day}")
    def day(day: str, book: str = ""):
        if not DAY.match(day):
            fail(422, "invalid_day")
        return journal.day(day, book)

    @app.get(base + "/entries/{ident}")
    def get(ident: str):
        return {"ok": True, "entry": journal.view(journal.store.entry(ident))}

    @app.patch(base + "/entries/{ident}")
    def patch(ident: str, body: dict = Body(...)):
        return {"ok": True, "entry": journal.view(change(journal, ident, body))}

    @app.get(base + "/entries/{ident}/image")
    def image(ident: str, w: int = 640):
        return FileResponse(journal.image(ident, w), media_type="image/jpeg", headers=KEEP)

    @app.get(base + "/entries/{ident}/file")
    def file(ident: str, download: bool = False):
        entry = journal.store.entry(ident, deleted=True)
        path = journal.store.path(entry)
        if path is None or not path.exists():
            fail(404, "no_file")
        return FileResponse(path, media_type=entry["mime"] or "application/octet-stream", filename=entry["name"] or (entry["local"].replace(":", "-") + entry["suffix"]),
                            content_disposition_type="attachment" if download else "inline", headers=KEEP)

    def of_day(day, book):
        if not DAY.match(day):
            fail(422, "invalid_day")
        return journal.book_of_day(day, book) or fail(404, "no_notebook")

    @app.post(base + "/days/{day}/page")
    def page(day: str, body: dict = Body(default={}), book: str = ""):
        """``do``: make, keep, discard, undo, another, add (what arrived later), tidy (with the model), said or model (which text)."""
        own = of_day(day, book)
        act(journal, own, day, str(body.get("do") or "make"))
        return {"ok": True, "page": journal.pages.view(own, day)}

    @app.patch(base + "/days/{day}/page")
    def correct(day: str, body: dict = Body(...), book: str = ""):
        own = of_day(day, book)
        journal.pages.correct(own, day, body)
        return {"ok": True, "page": journal.pages.view(own, day)}

    @app.get(base + "/days/{day}/page.html")
    def shown(day: str, book: str = ""):
        """The page alone, to look at from anywhere (the Hub's preview, a printer)."""
        own = of_day(day, book)
        css = (Path(__file__).resolve().parent.parent / "web" / "cuaderno" / "pagina.css").read_text(encoding="utf-8")
        return HTMLResponse(f'<!doctype html><html lang="{journal.trips.lang()}"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>{escape(day)}</title>'
                            f'<link rel="stylesheet" href="/static/hoard-theme.css"><style>body{{margin:0;background:var(--hoard-papel-2)}}{css}</style></head><body>{journal.pages.html(own, day)}</body></html>')

    @app.get(base + "/phone")
    def phone(request: Request):
        """The address a phone opens and its code to scan: the one in use, or this computer's in the private network."""
        from phileas_hoard.hoard_link import codes
        from phileas_hoard.hoard_link import phone as door
        host = request.headers.get("host", "")
        name, _, port = host.rpartition(":")
        url = f"{request.headers.get('x-forwarded-proto') or request.url.scheme}://{host}"
        if (name or port).strip("[]") in ("127.0.0.1", "localhost", "::1"):
            there = door.private_network(int(port) if port.isdigit() else 5221)
            url = str(there.get("url") or "").rstrip("/") if there.get("published") and not there.get("public") else ""
        url = url and url + "/cuaderno/"
        return {"ok": True, "url": url, "qr": codes.svg(codes.qr_matrix(url), size="220px", title=url) if url else ""}

    @app.get(base + "/books/{ident}/read")
    def read(ident: str):
        """The whole notebook, to read in the browser."""
        html = journal.books.html(journal.store.book(ident), source=lambda e, w: f"/api/journal/entries/{e['id']}/image?v={e['sha256'][:10]}&w={w}",
                                  voice=lambda e: f"/api/journal/entries/{e['id']}/file?v={e['sha256'][:10]}", fonts=lambda name: "/api/family/fonts/" + name)
        return HTMLResponse(html)

    @app.post(base + "/books/{ident}/export")
    def export(ident: str, body: dict = Body(default={})):
        """``format``: pdf, print, web or markdown; ``day`` for one page only."""
        return journal.books.export(journal.store.book(ident), str(body.get("format") or "pdf"), str(body.get("day") or "") or None)

    @app.get(base + "/exports/{name}/file")
    def exported(name: str):
        path = journal.books.folder / Path(name).name
        if not path.is_file():
            fail(404, "no_file")
        return FileResponse(path, filename=path.name)

    @app.patch(base + "/books/{ident}")
    def book(ident: str, body: dict = Body(...)):
        fields = {k: str(body[k]).strip()[:200] for k in ("title", "subtitle", "cover", "trip_id") if isinstance(body.get(k), str)}
        if fields.get("title"):
            fields["named"] = 1
        elif "title" in fields:
            fail(422, "title_required")
        return {"ok": True, "book": journal.book_view(journal.store.set_book(ident, **fields))}

    @app.post(base + "/books")
    def new_book(body: dict = Body(...)):
        title = str(body.get("title") or "").strip()[:200]
        if not title:
            fail(422, "title_required")
        return {"ok": True, "book": journal.book_view(journal.store.add_book(title, trip_id=str(body.get("trip_id") or ""), named=True))}

    @app.patch(base + "/settings")
    def settings(body: dict = Body(...)):
        if isinstance(body.get("places"), bool):
            journal.store.set_setting("places", body["places"])
        if isinstance(body.get("names"), list):
            journal.store.set_setting("names", [str(n).strip()[:80] for n in body["names"] if str(n).strip()][:200])
        return {"ok": True, "places": journal.keeps_places(), "names": journal.store.setting("names", [])}


def act(journal, book, day, do):
    pages = journal.pages
    if do == "make":
        pages.make(book, day)
    elif do in ("keep", "discard", "undo"):
        pages.decide(book, day, do)
    elif do == "another":
        pages.another(book, day)
    elif do == "add":
        pages.add_fresh(book, day)
    elif do == "tidy":
        pages.tidy(book, day, asked=True)
    elif do in ("said", "model"):
        pages.text_as(book, day, do)
    else:
        fail(422, "invalid_action")


def change(journal, ident, body):
    """What a person (or an agent) corrects in something already here."""
    store = journal.store
    entry = store.entry(ident, deleted=True)
    if isinstance(body.get("local"), str):
        entry = store.move_time(ident, body["local"])
    fields = {}
    for key in ("text", "place"):
        if isinstance(body.get(key), str):
            fields[key] = body[key].strip()[:20000 if key == "text" else 120]
    if "place" in fields:
        fields["place_from"] = "person"
    if "lat" in body and body["lat"] is None:
        fields.update(lat=None, lon=None, place="", place_from="")
    elif isinstance(body.get("lat"), (int, float)) and isinstance(body.get("lon"), (int, float)) and abs(body["lat"]) <= 90 and abs(body["lon"]) <= 180:
        fields.update(lat=float(body["lat"]), lon=float(body["lon"]), place_from="person")
    if fields:
        entry = store.update_entry(ident, person=True, **fields)
    marks = {k: int(body[k]) for k in ("star", "aside") if isinstance(body.get(k), bool)}
    if isinstance(body.get("deleted"), bool):
        marks["deleted_ts"] = store.clock() if body["deleted"] else None
    if isinstance(body.get("book"), str) and body["book"]:
        marks["book_id"] = store.book(body["book"])["id"]
    if marks:
        entry = store.update_entry(ident, **marks)
    if body.get("listen") is True and entry["kind"] == "voice":
        entry = store.update_entry(ident, heard={"state": "waiting"})
        journal.silent_until = 0
    journal.wake()
    return entry
