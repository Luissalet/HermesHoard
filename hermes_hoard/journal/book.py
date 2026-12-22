"""The whole notebook to keep: a book in PDF (to read or for a printer) and a copy for the browser with its photos, its maps
and the recordings, that opens without this app and without a network."""
from __future__ import annotations

import logging
import re
import shutil
import threading
import unicodedata
import zipfile
from datetime import date
from html import escape
from pathlib import Path

from . import media, sketch, web_page
from . import page as pg
from .places import km
from .store import MONTHS, fail
from .trips import days_of

log = logging.getLogger("hermes.journal")
WEB = Path(__file__).resolve().parent.parent / "web" / "cuaderno"
FONTS = {"literata.woff2": "Literata;font-weight:200 900", "literata-italic.woff2": "Literata;font-style:italic;font-weight:200 900", "radio-canada.woff2": "Radio Canada;font-weight:300 700"}
SAY = {"es": {"map": "Mapa del viaje", "days": ("día", "días"), "photos": ("foto", "fotos"), "made": "Hecho con lo que se fue dejando en el teléfono.", "credits": "Mapas: Natural Earth. Nombres de lugares: GeoNames (CC BY 4.0).", "to": "a"},
       "en": {"map": "Map of the trip", "days": ("day", "days"), "photos": ("photo", "photos"), "made": "Made from what was left on the phone along the way.", "credits": "Maps: Natural Earth. Place names: GeoNames (CC BY 4.0).", "to": "to"}}


def file_name(text, suffix):
    plain = "".join(c for c in unicodedata.normalize("NFD", text) if not unicodedata.combining(c))
    return (re.sub(r"[^A-Za-z0-9]+", "-", plain).strip("-").lower()[:60] or "cuaderno") + suffix


def dates(first, last, lang):
    a, b, names = date.fromisoformat(first), date.fromisoformat(last), MONTHS["en" if lang == "en" else "es"]
    if lang == "en":
        return f"{a.day} {names[a.month - 1]} {a.year}" if a == b else f"{a.day}{'' if a.month == b.month else ' ' + names[a.month - 1]} to {b.day} {names[b.month - 1]} {b.year}"
    if a == b:
        return f"{a.day} de {names[a.month - 1]} de {a.year}"
    return f"{a.day}{'' if a.month == b.month else ' de ' + names[a.month - 1]}{'' if a.year == b.year else f' de {a.year}'} a {b.day} de {names[b.month - 1]} de {b.year}"


class Books:
    def __init__(self, journal):
        self.j, self.busy = journal, threading.Lock()

    @property
    def folder(self):
        path = self.j.folder / "exports"
        path.mkdir(parents=True, exist_ok=True)
        return path

    def of_trip(self, trip_id):
        """The notebook of a trip with every day of it: the pages it has and, for the rest, what was left that day. The days with only bookings
        go together on one page. A trip nobody kept a notebook of makes a book too, and nothing is stored."""
        trip = next((t for t in self.j.trips.all() if t["id"] == trip_id), None)
        book = next((b for b in self.j.store.books() if trip_id and b["trip_id"] == trip_id), None)
        if trip is None and book is None:
            fail(404, "no_trip")
        book = dict(book) if book else {"id": "viaje-" + re.sub(r"[^A-Za-z0-9_-]", "", trip_id)[:60], "title": trip.get("title") or trip.get("name") or "", "subtitle": "", "cover": "", "trip_id": trip_id}
        have = {p["day"]: p for p in self.j.store.pages(book["id"]) if p["doc"]}
        out, bare = [p for p in have.values() if p["state"] != "discarded"], []
        for day in [*days_of(trip or {}), ""]:
            entries, bookings, lang = self.j.pages.material(book, day) if day and day not in have else ([], [], self.j.trips.lang())
            left = any(e for e in entries if not e["aside"])
            if bookings and not left:
                bare.append((day, bookings))
                continue
            if bare:
                out.append(self.booked(bare, lang))
                bare = []
            if left:
                out.append({"day": day, "state": "kept", "doc": pg.compose(entries, bookings, self.j.pages.places, day, lang=lang)})
        return {**book, "pages": sorted(out, key=lambda p: p["day"])} if out else fail(409, "no_pages")

    def booked(self, days, lang):
        """One page for some days in a row of which only the bookings are known: a paragraph for each day something happens."""
        places, blocks, way, seen = self.j.pages.places, [], [], []
        for day, bookings in days:
            told = [b for b in bookings if b["lines"] or b["kind"] != "lodging"] or ([] if blocks else bookings)
            if told:
                blocks.append({"id": f"p{len(blocks) + 1}", "t": "p", "text": (f"{web_page.long_day(day, lang).capitalize()}. " if len(days) > 1 else "") + ". ".join(", ".join([b["title"], *b["lines"]]) for b in told) + ".", "from": [], "at": day})
            way += pg.route([], bookings, places, day)
            seen += [b for b in bookings if b["id"] not in {x["id"] for x in seen}]
        first, last = days[0][0], days[-1][0]
        return {"day": first, "until": last, "state": "kept", "label": dates(first, last, lang) if first != last else "", "doc": {
            "v": 1, "day": first, "lang": lang, "title": pg.title_of([], seen, {}, [], first, lang), "hero": "", "blocks": blocks, "captions": {}, "bookings": [], "route": way, "names": {}, "voices": [], "left": [], "turn": 0, "text_by": "person"}}

    def days(self, book):
        """The kept pages; while none has been kept, the ones that wait."""
        if "pages" in book:
            return book["pages"]
        pages = [p for p in self.j.store.pages(book["id"]) if p["doc"] and p["state"] != "discarded"]
        return [p for p in pages if p["state"] == "kept"] or pages

    def about(self, book, pages):
        lang = self.j.trips.lang()
        return {"lang": lang, "when": dates(pages[0]["day"], pages[-1].get("until") or pages[-1]["day"], lang) if pages else "", "photos": sum(len(pg.photos_in(p["doc"])) for p in pages)}

    def way(self, pages):
        """The stops of the whole trip: each town once each time one gets there."""
        out = []
        for p in pages:
            for point in p["doc"].get("route") or []:
                name = point.get("town") or point.get("name") or ""
                if out and (name and out[-1].get("name") == name or km(point["lat"], point["lon"], out[-1]["lat"], out[-1]["lon"]) < 3):
                    continue
                out.append({**point, "name": name})
        return out

    def cover(self, book, pages, entries):
        chosen = next((e for e in entries if e["id"] == book["cover"]), None)
        heroes = [e for p in pages for e in entries if e["id"] == p["doc"].get("hero")]
        return chosen or max(heroes, key=lambda e: (e["star"], media.quality(e["look"])), default=None)

    # ------------------------------------------------------------------ for the browser
    def html(self, book, *, source, voice, fonts, head=""):
        pages = self.days(book) or fail(409, "no_pages")
        entries, about = self.j.store.entries(book["id"], deleted=True), self.about(book, pages)
        lang, say, cover = about["lang"], SAY["en" if about["lang"] == "en" else "es"], self.cover(book, pages, entries)
        n = lambda count, names: f"{count} {names[count != 1]}"  # noqa: E731
        out = [f'<header class="tapa{" con" if cover else ""}">' + (f'<img src="{escape(source(cover, 2400), quote=True)}" alt="">' if cover else "")
               + f'<div><h1>{web_page.typeset(book["title"])}</h1>' + (f'<p class="sub">{web_page.typeset(book["subtitle"])}</p>' if book["subtitle"] else "") + f'<p>{about["when"]}</p></div></header>']
        drawn = sketch.draw(self.j.pages.places, self.way(pages), width=760, height=560, lang=lang, title=say["map"], text=.95)
        index = "".join(f'<li><a href="#d{p["day"]}"><span>{(p.get("label") or web_page.long_day(p["day"], lang))}</span>{web_page.typeset(p["doc"].get("title") or "")}</a></li>' for p in pages)
        out.append(f'<section class="plan">{drawn}<ol>{index}</ol></section>')
        for p in pages:
            out.append(web_page.day_html(p["doc"], [e for e in entries if e["day"] == p["day"] or e["id"] in pg.photos_in(p["doc"])], source, self.j.pages.places, voice=voice))
        out.append(f'<footer class="colofon"><p>{n(len(pages), say["days"])}, {n(about["photos"], say["photos"])}. {say["made"]}</p><p>{say["credits"]}</p></footer>')
        faces = "".join(f'@font-face{{font-family:"{family.split(";")[0]}";{family.split(";", 1)[1]};font-display:swap;src:url("{fonts(name)}") format("woff2")}}' for name, family in FONTS.items())
        css = faces + (WEB / "pagina.css").read_text(encoding="utf-8") + (WEB / "libro.css").read_text(encoding="utf-8")
        return (f'<!doctype html>\n<html lang="{lang}"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>{escape(book["title"])}</title>{head}'
                f'<style>{css}</style></head><body><main>{"".join(out)}</main><script>{(WEB / "libro.js").read_text(encoding="utf-8")}</script></body></html>')

    def web(self, book):
        """A folder in a ZIP: open ``index.html`` and there it is, in twenty years too."""
        pages = self.days(book) or fail(409, "no_pages")
        target, part = self.folder / file_name(book["title"], ".zip"), self.folder / f"{book['id']}.zip.part"
        files, store = {}, self.j.store

        def source(entry, width):
            made = media.copy(store.path(entry), store.cache, entry["sha256"], width) if entry["sha256"] else None
            if made is None:
                return ""
            name = f"fotos/{entry['local'][:16].replace(':', '').replace('T', '-')}-{entry['id'][-4:]}{'-g' if width > 1280 else ''}.jpg"
            files[name] = made
            return name

        def voice(entry):
            path = store.path(entry)
            if path is None or not path.exists():
                return ""
            name = f"voces/{entry['local'][:16].replace(':', '').replace('T', '-')}-{entry['id'][-4:]}{entry['suffix']}"
            files[name] = path
            return name
        html = self.html(book, source=source, voice=voice, fonts=lambda name: "letras/" + name)
        from phileas_hoard.hoard_link import fam_gestures
        root = file_name(book["title"], "")
        with zipfile.ZipFile(part, "w", zipfile.ZIP_STORED) as z:
            z.writestr(f"{root}/index.html", html, zipfile.ZIP_DEFLATED)
            for name in FONTS:
                body = fam_gestures.font(name)
                if body:
                    z.writestr(f"{root}/letras/{name}", body)
            for name, path in files.items():
                z.write(path, f"{root}/{name}")
            z.writestr(f"{root}/texto.md", self.markdown(book, pages), zipfile.ZIP_DEFLATED)
        part.replace(target)
        return target

    def markdown(self, book, pages=None):
        pages = pages or self.days(book)
        about = self.about(book, pages)
        out = [f"# {book['title']}", "", *([book["subtitle"], ""] if book["subtitle"] else []), about["when"], ""]
        for p in pages:
            out += ["## " + (p["doc"].get("title") or ""), "", "*" + (p.get("label") or web_page.long_day(p["day"], about["lang"])) + "*", ""]
            out += [line for b in p["doc"].get("bookings") or [] for line in ["- " + ", ".join([b["title"], *b["lines"]])]] + ([""] if p["doc"].get("bookings") else [])
            for b in p["doc"].get("blocks") or []:
                if b["t"] == "p":
                    out += [b["text"], ""]
        return "\n".join(out).strip() + "\n"

    # ------------------------------------------------------------------ as a book
    def source(self, book, assets, only=None):
        """The book as data (``hoard.book/1``) with its photos and maps in ``assets``."""
        pages = [p for p in self.days(book) if only is None or p["day"] == only] or fail(409, "no_pages")
        store, about = self.j.store, self.about(book, pages)
        entries, lang, say = {e["id"]: e for e in store.entries(book["id"], deleted=True)}, about["lang"], SAY["en" if about["lang"] == "en" else "es"]

        def photo(ident, doc, **more):
            e = entries.get(ident)
            made = media.copy(store.path(e), store.cache, e["sha256"], 2400) if e and e["sha256"] else None
            if made is None:
                return None
            name = f"{ident}.jpg"
            if not (assets / name).exists():
                shutil.copyfile(made, assets / name)
            caption = (doc.get("captions") or {}).get(ident)
            return {"src": name, **({"caption": caption} if caption else {}), **({"focus": e["look"]["focus"]} if (e["look"] or {}).get("focus") else {}), **more}

        def drawn(route, name, **more):
            svg = sketch.draw(self.j.pages.places, route, lang=lang, **more)
            if not svg:
                return ""
            (assets / name).write_text(svg, encoding="utf-8")
            return name
        chapters = []
        if only is None and len(pages) > 1:
            whole = drawn(self.way(pages), "viaje.svg", width=640, height=640, title=say["map"], text=.8)
            if whole:
                chapters.append({"kind": "sheet", "title": say["map"], "boxes": [{"src": whole, "x": 15, "y": 45, "w": 160, "h": 160, "fit": "contain"}]})
        for p in pages:
            doc, blocks = p["doc"], []
            for b in doc.get("blocks") or []:
                if b["t"] == "p":
                    blocks.append({"t": "p", "id": f"{p['day']}-{b['id']}", "c": b["text"]})
                elif b["t"] == "photo":
                    one = photo(b["photo"], doc)
                    if one:
                        blocks.append({"t": "image", **one, "fit": "page"})
                elif b["t"] == "photos":
                    several = [x for row in b["rows"] for i in row if (x := photo(i, doc))]
                    if len(several) > 1:
                        blocks.append({"t": "images", "images": several[:10]})
                    elif several:
                        blocks.append({"t": "image", **several[0], "fit": "width"})
            hero = photo(doc["hero"], doc) if doc.get("hero") else None
            chart = drawn(doc.get("route") or [], f"mapa-{p['day']}.svg", height=440, text=1.45)
            lines = [{"k": x, "v": b["title"]} if len(x := " ".join(b["lines"][:1])) < 9 and x[:1].isdigit() else ", ".join([b["title"], *b["lines"]]) for b in doc.get("bookings") or []]
            chapters.append({"id": "d" + p["day"], "title": doc.get("title") or "", "label": (p.get("label") or web_page.long_day(p["day"], lang)), **({"image": hero["src"], "focus": hero.get("focus")} if hero else {}),
                             "aside": {**({"lines": lines} if lines else {}), **({"map": chart} if chart else {})}, "blocks": blocks})
        cover = self.cover(book, pages, list(entries.values()))
        return {"title": book["title"] if only is None else pages[0]["doc"].get("title") or book["title"], **({"subtitle": book["subtitle"]} if book["subtitle"] and only is None else {}), "lang": lang, "design": "lamina",
                "front": {"half-title": False, "title-page": only is None, "contents": "front" if only is None and len(pages) > 3 else "none"}, "options": {"open": "any", "float": False},
                "colophon": f"{about['when']}. {say['made'] + ' ' if entries else ''}{say['credits']}" if only is None else "", "chapters": chapters,
                **({"cover": {"image": f"{cover['id']}.jpg", "layout": "full"}} if cover and photo(cover["id"], {}) else {})}

    def pdf(self, book, *, kind="screen", only=None):
        try:
            from phileas_hoard.hoard_link import fam_book
        except ImportError:
            fail(503, "no_book_engine")
        if not fam_book.available():
            fail(503, "no_book_engine")
        assets = self.folder / f"{book['id']}-{only or 'libro'}-datos"
        shutil.rmtree(assets, ignore_errors=True)
        assets.mkdir(parents=True)
        try:
            data = self.source(book, assets, only)
            if not data["colophon"]:
                del data["colophon"]
            name = file_name(f"{book['title']} {only or ''}{' imprenta' if kind == 'print' else ''}", ".pdf")
            made = fam_book.render(data, str(self.folder / name), assets=str(assets), **({"kind": "print"} if kind == "print" else {}))
            extra = []
            if kind == "print" and only is None and data.get("cover"):
                cover = self.folder / file_name(f"{book['title']} cubierta", ".pdf")
                fam_book.cover(data, str(cover), pages=made["pages"], assets=str(assets))
                extra.append(cover)
            return Path(made["path"]), {"pages": made["pages"], "cover": extra[0].name if extra else ""}
        except fam_book.BookError as exc:
            log.warning("the book could not be set: %s", exc)
            fail(500, "book_failed", message=str(exc)[:300])
        finally:
            shutil.rmtree(assets, ignore_errors=True)

    def export(self, book, kind, only=None):
        """``pdf`` to read, ``print`` for a printer (with its cover) or ``web``; ``only`` one day."""
        if not self.busy.acquire(timeout=240):
            fail(503, "busy")
        try:
            more = {}
            if kind == "web":
                path = self.web(book)
            elif kind in ("pdf", "print"):
                path, more = self.pdf(book, kind="print" if kind == "print" else "screen", only=only)
            elif kind == "markdown":
                path = self.folder / file_name(book["title"], ".md")
                path.write_text(self.markdown(book), encoding="utf-8")
            else:
                fail(422, "invalid_format")
        finally:
            self.busy.release()
        return {"ok": True, "name": path.name, "bytes": path.stat().st_size, "path": str(path), "url": f"/api/journal/exports/{path.name}/file", **more}
