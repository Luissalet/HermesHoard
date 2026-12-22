"""The notebook inside the family: its things and what they look like, and an agent's changes to a page kept apart until the
person keeps or discards them. A page the night prepared waits the same way, so the Hub can show it with everything else."""
from __future__ import annotations

import logging

from fastapi import HTTPException

from phileas_hoard.hoard_link import fam_materials as fm
from phileas_hoard.hoard_link.agentkit import AppError
from phileas_hoard.hoard_link.fam_proposals import MISSING

from . import page as pg
from . import web_page

log = logging.getLogger("hermes.journal")
KINDS = ("notebook", "page", "note")
SAY = {"es": {"kept": "Página del día", "title": "Título", "text": "Texto", "caption": "Pie de foto", "request": "La página del día", "photos": ("foto", "fotos"), "notes": ("nota", "notas"), "days": ("día", "días"),
              "photo": "Foto", "voice": "Nota de voz", "note": "Nota", "video": "Vídeo"},
       "en": {"kept": "Page of the day", "title": "Title", "text": "Text", "caption": "Caption", "request": "The page of the day", "photos": ("photo", "photos"), "notes": ("note", "notes"), "days": ("day", "days"),
              "photo": "Photo", "voice": "Voice note", "note": "Note", "video": "Video"}}


def count(n, names):
    return f"{n} {names[n != 1]}"


class Family:
    def __init__(self, journal):
        self.j = journal

    @property
    def say(self):
        return SAY[self.j.trips.lang()]

    def split(self, ident):
        book, _, day = ident.partition("~")
        return self.j.store.book(book), day

    def named(self, title, day):
        """A page by its title and its day, or only by the day when the title says no more than that."""
        long = web_page.long_day(day, self.j.trips.lang())
        return f"{title}, {long}" if title and not long.lower().startswith(title.lower()) else long[:1].upper() + long[1:]

    # ------------------------------------------------------------------ proposals
    def load(self, _svc, ident):
        try:
            book, day = self.split(ident)
        except HTTPException:
            return None
        page = self.j.store.page(book["id"], day)
        if page is None or not page["doc"]:
            return None
        doc = page["doc"]
        return {"title": doc.get("title") or "", "kept": page["state"] == "kept", "blocks": [{"id": b["id"], "text": b["text"]} for b in doc.get("blocks") or [] if b["t"] == "p"],
                "photos": [{"id": i, "caption": (doc.get("captions") or {}).get(i, "")} for i in pg.photos_in(doc)]}

    def apply(self, _svc, ref, value):
        book, day = self.split(ref.id)
        pages, parts = self.j.pages, ref.parts
        try:
            if parts == ("kept",):
                if value:
                    pages.decide(book, day, "keep")
                else:
                    self.j.store.save_page(book["id"], day, state="proposed", why="undo")
            elif parts == ("title",):
                pages.correct(book, day, {"title": value or ""})
            elif parts[0] == "blocks" and len(parts) == 3 and parts[2] == "text":
                pages.correct(book, day, {"block": parts[1], "text": value or ""})
            elif parts[0] == "blocks" and len(parts) == 2 and value is MISSING:
                pages.correct(book, day, {"block": parts[1], "text": ""})
            elif parts[0] == "blocks" and len(parts) == 2:
                page = pages.correct(book, day, {"add": True, "text": value["text"]})
                made = page["doc"]["blocks"][-1]["id"]
                pages.correct(book, day, {"move": made, "after": ref.after})
                return "blocks/" + made
            elif parts[0] == "photos" and len(parts) == 3:
                pages.correct(book, day, {"photo": parts[1], "caption": value or ""})
            else:
                raise AppError("invalid_arguments", f"A page has no {ref.path}.")
        except HTTPException as exc:
            raise AppError("conflict", str(exc.detail), status=exc.status_code) from exc
        return None

    def label(self, doc, path):
        parts, say = path.split("/"), self.say
        if parts[0] == "blocks":
            at = next((i for i, b in enumerate((doc or {}).get("blocks") or []) if b["id"] == parts[1]), None)
            return say["text"] if at is None else f"{say['text']}, {at + 1}"
        return say["caption"] if parts[0] == "photos" else say.get(parts[0], parts[0])

    def title(self, _svc, ident):
        book, day = self.split(ident)
        page = self.j.store.page(book["id"], day)
        return self.named((page or {"doc": {}})["doc"].get("title") or book["title"], day)

    def propose(self, proposals):
        """Take part in the app's store of proposals, and tell it when a page is ready or decided."""
        proposals.kind("page", load=self.load, apply=self.apply, label=self.label, title=self.title, url=lambda ident, path: "/cuaderno/#/pagina/" + ident.partition("~")[2])

        def told(book, page):
            uri = f"hoard://hermes/page/{book['id']}~{page['day']}"
            waiting = [p for p in proposals.list(uri=uri, limit=20)["proposals"] if p.get("agent") == "hermes" and p["status"] in ("open", "ready")]
            if page["state"] == "proposed" and not waiting:
                doc = page["doc"]
                n, notes = len(pg.photos_in(doc)), len({i for b in doc.get("blocks") or [] if b["t"] == "p" for i in b.get("from") or []})
                about = ", ".join(x for x in (count(n, self.say["photos"]) if n else "", count(notes, self.say["notes"]) if notes else "") if x)
                made = proposals.open(uri, self.say["request"], agent="hermes", bind=False, changes=[{"path": "kept", "after": True, "reason": about}])
                proposals.ready(made["id"], about)
            elif page["state"] != "proposed":
                for p in waiting:
                    if p["counts"]["pending"]:
                        proposals.withdraw(p["id"])
        self.j.on_page.append(told)

    # ------------------------------------------------------------------ things, what they look like and what they give
    def things(self, q):
        if not self.j.there():
            return []
        out, say, lang = [], self.say, self.j.trips.lang()
        spans, books = self.j.store.spans(), {b["id"]: b for b in self.j.store.books()}
        mine = lambda b: {"uri": "hoard://hermes/notebook/" + b["id"], "title": b["title"]}  # noqa: E731
        if q.wants("notebook"):
            for b in books.values():
                if b["id"] in spans and (not q.id or q.id == b["id"]):
                    first, last = spans[b["id"]]
                    pages = [p for p in self.j.store.pages(b["id"]) if p["state"] == "kept"]
                    out.append(fm.thing("notebook", b["id"], b["title"], updated=max([b["updated_ts"], *[p["updated_ts"] for p in pages]]), created=b["created_ts"],
                                        summary=f"{web_page.long_day(first, lang)}{'' if first == last else (' to ' if lang == 'en' else ' a ') + web_page.long_day(last, lang)}, {count(len(pages), say['days'])}",
                                        revision=f"r-{int(b['updated_ts'])}-{sum(p['revision'] for p in pages)}"))
        if q.wants("page"):
            for p in self.j.store.pages():
                ident = f"{p['book_id']}~{p['day']}"
                if p["state"] == "discarded" or not p["doc"] or q.id and q.id != ident:
                    continue
                out.append(fm.thing("page", ident, self.named(p["doc"].get("title") or "", p["day"]), updated=p["updated_ts"], created=p["created_ts"],
                                    summary=next((b["text"] for b in p["doc"].get("blocks") or [] if b["t"] == "p"), count(len(pg.photos_in(p["doc"])), say["photos"]))[:150], revision=f"r-{p['revision']}", project=mine(books[p["book_id"]])))
        if q.wants("note"):
            if q.id:
                rows = [e for e in [self.j.store.entry_row(self.j.store.db.one("SELECT * FROM entries WHERE id = ? AND deleted_ts IS NULL", (q.id,)))] if e]
            else:
                rows = [self.j.store.entry_row(r) for r in self.j.store.db.query("SELECT * FROM entries WHERE deleted_ts IS NULL ORDER BY updated_ts DESC LIMIT ?", (500 if q.text else q.limit,))]
            for e in rows:
                name = e["text"].strip().split("\n")[0][:80] or f"{say['note' if e['kind'] == 'text' else e['kind']]}, {web_page.long_day(e['day'], lang)} {e['local'][11:16]}"
                formats = {"photo": ["image/jpeg"], "voice": ["text/plain", "audio/webm"], "text": ["text/plain"]}.get(e["kind"], [])
                out.append(fm.thing("note", e["id"], name, updated=e["updated_ts"], created=e["created_ts"], summary=", ".join(x for x in (web_page.long_day(e["day"], lang), e["local"][11:16], e["place"]) if x),
                                    revision=f"r-{int(e['updated_ts'])}", project=mine(books[e["book_id"]]), type={"photo": "image", "voice": "audio", "video": "video"}.get(e["kind"], "text"), formats=formats))
        return out

    def find(self, ref):
        try:
            if ref.kind == "note":
                return self.j.store.entry(ref.id)
            book, day = (self.j.store.book(ref.id), "") if ref.kind == "notebook" else self.split(ref.id)
            page = self.j.store.page(book["id"], day) if day else None
            return (book, day, page) if ref.kind == "notebook" or page else None
        except HTTPException:
            return None

    def picture(self, ident, width=1280):
        try:
            return fm.image(self.j.image(ident, width))
        except HTTPException:
            return None

    def preview(self, ref):
        found = self.find(ref)
        if found is None:
            return None
        if ref.kind == "note":
            path = self.j.store.path(found)
            blocks = [self.picture(found["id"])] if found["kind"] == "photo" else [fm.audio(path)] if found["kind"] == "voice" and path else []
            if found["text"]:
                blocks.append(fm.text(found["text"]))
            if found["lat"] is not None:
                blocks.append({"as": "place", "lat": found["lat"], "lon": found["lon"], "label": found["place"]})
            return [b for b in blocks if b]
        book, day, page = found
        pages = [page] if page else self.j.books.days(book)
        photos = [self.picture(i) for p in pages for i in (pg.photos_in(p["doc"]) if page else [p["doc"].get("hero")]) if i][:24]
        photos = [p for p in photos if p]
        text = "\n\n".join(b["text"] for b in page["doc"].get("blocks") or [] if b["t"] == "p") if page else self.j.books.markdown(book, pages) if pages else ""
        return [b for b in (fm.gallery(photos, total=len(photos)) if photos else None, fm.text(text, format="markdown") if text else None) if b]

    def material(self, ref, type_):
        found = self.find(ref)
        if found is None:
            return None
        if ref.kind == "note":
            if type_ == "text/plain":
                return fm.content(found["text"], "text/plain")
            return fm.file(self.j.image(found["id"], 2400) if type_ == "image/jpeg" else self.j.store.path(found))
        book, day, page = found
        if type_ == "text/markdown":
            return fm.content(self.j.books.markdown(book, [page] if page else None))
        kind = {"document/pdf": "pdf", "data/zip": "web"}[type_]
        return fm.file(self.j.books.export(book, kind, day or None)["path"])
