"""The pages through the days: prepared at night, kept, corrected, discarded and undone.

A page nobody has touched follows what the day has. One that was kept or corrected is the person's: what arrives later is
offered beside it (``fresh``) and goes in only when they say so.
"""
from __future__ import annotations

import logging
import re
import time
from datetime import datetime, timedelta, timezone

from . import page as pg
from . import web_page, words
from .places import Places
from .store import fail

log = logging.getLogger("hermes.journal")
EVENING, BACK_DAYS = (22, 30), 45


class Pages:
    def __init__(self, journal, ask=None):
        self.j, self._ask = journal, ask
        self.places = Places(journal.folder / "cache")
        self.no_model_until = 0.0

    # ------------------------------------------------------------------ what a day has
    def material(self, book, day):
        lang = self.j.trips.lang()
        return self.j.store.entries(book["id"], day), self.j.trips.bookings(book["trip_id"], day, lang), lang

    def before(self, book, day):
        """The shape of the photo that opened the page before, so that two days do not begin alike."""
        old = [p for p in self.j.store.pages(book["id"]) if p["day"] < day and p["state"] != "discarded" and p["doc"].get("hero")]
        if not old:
            return None
        try:
            return pg.shape(self.j.store.entry(old[-1]["doc"]["hero"], deleted=True))
        except Exception:  # noqa: BLE001
            return None

    def make(self, book, day, *, turn=0, written=None, why="made"):
        """Compose the page and leave it for the person to decide."""
        entries, bookings, lang = self.material(book, day)
        if not any(e for e in entries if not e["aside"]):
            fail(409, "nothing_that_day")
        said = words.paragraphs(words.said(entries))
        doc = pg.compose(entries, bookings, self.places, day, lang=lang, turn=turn, before=self.before(book, day), written=written)
        doc["versions"] = {"said": said, **({"model": written} if written is not None else {})}
        return self.j.store.save_page(book["id"], day, doc=doc, state="proposed", mark=pg.fingerprint(entries, bookings), edited=False, why=why)

    def fresh(self, book, day, page, entries=None, bookings=None):
        """What arrived after the page was made: ``None`` when it is up to date."""
        if entries is None:
            entries, bookings, _ = self.material(book, day)
        if page["mark"] == pg.fingerprint(entries, bookings):
            return None
        doc = page["doc"]
        known = set(pg.photos_in(doc)) | {r["id"] for r in doc.get("left") or []} | set(doc.get("dropped") or [])
        told = {i for b in doc.get("blocks") or [] if b["t"] == "p" for i in b.get("from") or []} | set(doc.get("dropped") or [])
        photos = [e["id"] for e in entries if pg.usable(e) and e["id"] not in known]
        notes = [r["id"] for r in words.said(entries) if r["id"] not in told]
        return {"photos": photos, "notes": notes} if photos or notes else None

    # ------------------------------------------------------------------ correcting
    def current(self, book, day):
        page = self.j.store.page(book["id"], day)
        if page is None or page["state"] == "discarded" and not page["doc"]:
            fail(404, "no_page")
        return page

    def save(self, book, day, page, doc, why):
        return self.j.store.save_page(book["id"], day, doc=doc, edited=True, mark=page["mark"], why=why)

    def correct(self, book, day, body):
        page = self.current(book, day)
        doc = {**page["doc"], "blocks": [dict(b) for b in page["doc"].get("blocks") or []], "captions": dict(page["doc"].get("captions") or {}),
               "left": list(page["doc"].get("left") or []), "dropped": list(page["doc"].get("dropped") or [])}
        find = lambda ident: next((b for b in doc["blocks"] if b["id"] == ident), None) or fail(404, "no_block")  # noqa: E731
        if isinstance(body.get("title"), str):
            doc["title"] = body["title"].strip()[:160]
        if isinstance(body.get("block"), str) and isinstance(body.get("text"), str):
            block, text = find(body["block"]), body["text"].strip()
            parts = [p.strip() for p in re.split(r"\n\s*\n|\n", text) if p.strip()]
            at = doc["blocks"].index(block)
            if not parts:
                doc["dropped"] += block.get("from") or []
                doc["blocks"].remove(block)
            else:
                block["text"] = parts[0]
                for n, part in enumerate(parts[1:], 1):
                    doc["blocks"].insert(at + n, {"id": self.fresh_id(doc, "p"), "t": "p", "text": part, "from": block.get("from") or [], "at": block.get("at") or ""})
            doc["text_by"] = "person"
        elif isinstance(body.get("text"), str) and body.get("add") is True:
            doc["blocks"].append({"id": self.fresh_id(doc, "p"), "t": "p", "text": body["text"].strip(), "from": [], "at": f"{day}T23:59:00"})
        if isinstance(body.get("photo"), str):
            self.correct_photo(book, day, doc, body)
        if isinstance(body.get("move"), str):
            block = find(body["move"])
            doc["blocks"].remove(block)
            at = 0 if not body.get("after") else doc["blocks"].index(find(body["after"])) + 1
            doc["blocks"].insert(at, block)
        return self.save(book, day, page, doc, "corrected")

    @staticmethod
    def fresh_id(doc, letter):
        used = {b["id"] for b in doc["blocks"]}
        return next(f"{letter}{n}" for n in range(1, 999) if f"{letter}{n}" not in used)

    def take_out(self, doc, ident):
        if doc.get("hero") == ident:
            doc["hero"] = ""
        by_id = {e["id"]: e for e in self.j.store.entries(day=doc["day"])}
        for b in list(doc["blocks"]):
            if b["t"] == "photo" and b["photo"] == ident:
                doc["blocks"].remove(b)
            elif b["t"] == "photos" and any(ident in row for row in b["rows"]):
                rest = [by_id[i] for row in b["rows"] for i in row if i != ident and i in by_id]
                if rest:
                    b["rows"] = pg.rows_of(rest)
                else:
                    doc["blocks"].remove(b)

    def correct_photo(self, book, day, doc, body):
        ident = body["photo"]
        entry = self.j.store.entry(ident)
        if isinstance(body.get("caption"), str):
            text = body["caption"].strip()[:400]
            doc["captions"].pop(ident, None)
            if text:
                doc["captions"][ident] = text
        if body.get("remove") is True:
            self.take_out(doc, ident)
            doc["dropped"].append(ident)
        if body.get("hero") is True:
            old = doc.get("hero")
            self.take_out(doc, ident)
            doc["hero"] = ident
            if old and old != ident:
                self.put_in(doc, self.j.store.entry(old))
        if body.get("add") is True and ident not in pg.photos_in(doc):
            self.put_in(doc, entry)
        if body.get("add") is True or body.get("hero") is True:
            doc["left"] = [r for r in doc["left"] if r["id"] != ident]
            doc["dropped"] = [i for i in doc["dropped"] if i != ident]

    def put_in(self, doc, entry):
        """A photo beside the ones of its moment, or in its place in time."""
        by_id = {e["id"]: e for e in self.j.store.entries(day=doc["day"])}
        by_id[entry["id"]] = entry
        groups = [b for b in doc["blocks"] if b["t"] == "photos" and sum(len(r) for r in b["rows"]) < 6]
        near = min(groups, key=lambda b: min(words.minutes(by_id[i]["local"], entry["local"]) for row in b["rows"] for i in row if i in by_id), default=None)
        if near is not None:
            photos = sorted([by_id[i] for row in near["rows"] for i in row if i in by_id] + [entry], key=lambda e: e["ts"])
            near["rows"] = pg.rows_of(photos)
            return
        at = max((i for i, b in enumerate(doc["blocks"]) if b["t"] == "p" and (b.get("at") or "") <= entry["local"]), default=-1)
        doc["blocks"].insert(at + 1, {"id": self.fresh_id(doc, "f"), "t": "photos", "rows": [[entry["id"]]]})

    def another(self, book, day):
        """The same words and the same corrections in another arrangement."""
        page = self.current(book, day)
        old, (entries, bookings, lang) = page["doc"], self.material(book, day)
        gone = set(old.get("dropped") or [])
        entries = [e for e in entries if e["id"] not in gone]
        written = [{"text": b["text"], "from": b.get("from") or [], "at": b.get("at") or day, "place": ""} for b in old["blocks"] if b["t"] == "p"]
        doc = pg.compose(entries, bookings, self.places, day, lang=lang, turn=int(old.get("turn") or 0) + 1, before=self.before(book, day), written=written)
        doc.update(title=old.get("title") or doc["title"], captions={**doc["captions"], **(old.get("captions") or {})}, versions=old.get("versions") or {}, text_by=old.get("text_by") or "person",
                   dropped=sorted(gone))
        return self.j.store.save_page(book["id"], day, doc=doc, why="another")

    def text_as(self, book, day, which):
        """Back to their own words as they were left, or to the tidied version."""
        page = self.current(book, day)
        doc, version = dict(page["doc"]), (page["doc"].get("versions") or {}).get(which)
        if not version:
            fail(409, "no_such_version")
        photos = [b for b in doc["blocks"] if b["t"] != "p"]
        moments = {b["id"]: next((p.get("at") or "" for p in reversed(doc["blocks"][:i]) if p["t"] == "p"), "") for i, b in enumerate(doc["blocks"]) if b["t"] != "p"}
        blocks = [{"id": f"p{i + 1}", "t": "p", "text": p["text"], "from": p["from"], "at": p["at"]} for i, p in enumerate(version)]
        for b in photos:
            at = max((i for i, p in enumerate(blocks) if p["t"] == "p" and p["at"] <= (moments[b["id"]] or "~")), default=-1)
            while at + 1 < len(blocks) and blocks[at + 1]["t"] != "p":
                at += 1
            blocks.insert(at + 1, b)
        doc.update(blocks=blocks, text_by="person" if which == "said" else "model")
        return self.j.store.save_page(book["id"], day, doc=doc, why="text")

    def add_fresh(self, book, day):
        """What arrived later, put in its place without moving what was there."""
        page = self.current(book, day)
        entries, bookings, lang = self.material(book, day)
        new = self.fresh(book, day, page, entries, bookings)
        doc = {**page["doc"], "blocks": [dict(b) for b in page["doc"]["blocks"]], "left": list(page["doc"].get("left") or []), "captions": dict(page["doc"].get("captions") or {})}
        if new:
            for p in words.paragraphs([r for r in words.said(entries) if r["id"] in new["notes"]]):
                at = max((i for i, b in enumerate(doc["blocks"]) if b["t"] == "p" and (b.get("at") or "") <= p["at"]), default=-1)
                doc["blocks"].insert(at + 1, {"id": self.fresh_id(doc, "p"), "t": "p", "text": p["text"], "from": p["from"], "at": p["at"]})
            chosen, left = pg.choose([e for e in entries if e["id"] in new["photos"]])
            doc["left"] += left
            for e in chosen:
                if not doc.get("hero"):
                    doc["hero"] = e["id"]
                else:
                    self.put_in(doc, e)
                if e["text"]:
                    doc["captions"].setdefault(e["id"], words.clean(e["text"]).rstrip("."))
        names, points = pg.whereabouts(entries, self.places, lang)
        doc.update(route=pg.route(points, bookings, self.places, day), names={k: v for k, v in names.items() if v},
                   bookings=[{"id": b["id"], "kind": b["kind"], "title": b["title"], "lines": b["lines"]} for b in bookings])
        return self.j.store.save_page(book["id"], day, doc=doc, mark=pg.fingerprint(entries, bookings), why="added")

    def decide(self, book, day, decision):
        page = self.j.store.page(book["id"], day) or fail(404, "no_page")
        if decision == "undo":
            page = self.j.store.undo_page(book["id"], day)
        elif decision in ("keep", "discard"):
            state = {"keep": "kept", "discard": "discarded"}[decision]
            if page["state"] != state:
                page = self.j.store.save_page(book["id"], day, state=state, why=decision)
        else:
            fail(422, "invalid_decision")
        self.told(book, page)
        return page

    def told(self, book, page):
        """The family hears of it when there is a Hub; without one nothing waits."""
        for hook in self.j.on_page:
            try:
                hook(book, page)
            except Exception:  # noqa: BLE001
                log.debug("page hook failed", exc_info=True)

    # ------------------------------------------------------------------ at night
    def clock(self):
        """The time where the person is: that of the last thing they left."""
        row = self.j.store.db.one("SELECT offset_min FROM entries WHERE deleted_ts IS NULL ORDER BY created_ts DESC LIMIT 1")
        offset = row["offset_min"] if row else -time.timezone // 60
        return datetime.fromtimestamp(self.j.clock(), timezone(timedelta(minutes=offset)))

    def nightly(self):
        """Prepare what is missing. Called every half minute: it does one thing at a time and does nothing when all is done."""
        now = self.clock()
        today = (now - timedelta(hours=4)).date().isoformat()
        since = (now - timedelta(days=BACK_DAYS)).date().isoformat()
        evening = (now.hour, now.minute) >= EVENING or now.hour < 4
        waiting = self.j.store.db.one("SELECT count(*) AS n FROM entries WHERE deleted_ts IS NULL AND media IN ('ready', 'reduced') AND kind = 'photo' AND look = ''")["n"]
        if waiting:
            return
        for row in self.j.store.db.query("SELECT DISTINCT book_id, day FROM entries WHERE deleted_ts IS NULL AND aside = 0 AND day >= ? AND day <= ? ORDER BY day", (since, today)):
            if row["day"] == today and not evening:
                continue
            book, page = self.j.store.book(row["book_id"]), self.j.store.page(row["book_id"], row["day"])
            if page is None or page["state"] == "proposed" and not page["edited"] and self.fresh(book, row["day"], page):
                last = self.j.store.db.one("SELECT max(created_ts) AS ts FROM entries WHERE book_id = ? AND day = ?", (row["book_id"], row["day"]))["ts"]
                if self.j.clock() - last < 90:                           # things are still arriving
                    continue
                self.told(book, self.make(book, row["day"], why="night"))
                return
        if (now.hour >= 22 or now.hour < 8) and self.j.clock() >= self.no_model_until:
            for page in self.j.store.pages():
                doc = page["doc"]
                if since <= page["day"] and page["state"] == "proposed" and not page["edited"] and "tidied" not in doc and any(b["t"] == "p" for b in doc.get("blocks") or []):
                    self.tidy(self.j.store.book(page["book_id"]), page["day"])
                    return

    def ask(self, messages, schema):
        if self._ask is not None:
            return self._ask(messages, schema)
        from phileas_hoard.travel.llm import _json, make_link_chat
        answer = make_link_chat()(messages, schema)
        if not answer.get("ok"):
            log.info("no model for the text of the page: %s", answer.get("error"))
            return None
        return _json(answer.get("text") or "")

    def tidy(self, book, day, *, asked=False):
        """Let the model put their sentences in order; what it adds is refused (:func:`words.faithful`)."""
        page = self.current(book, day)
        entries, bookings, lang = self.material(book, day)
        rows = words.said(entries)
        names, _ = pg.whereabouts(entries, self.places, lang)
        allowed = [*names.values(), *[x for b in bookings for x in (b["title"], *b["lines"])]]
        text, report = words.tidy(rows, self.ask, lang, allowed)
        if report.get("why") == "no_answer":
            self.no_model_until = self.j.clock() + 900
            if asked:
                fail(503, "no_model")
            return page
        doc = dict(page["doc"])
        doc["tidied"] = report
        doc["versions"] = {**(doc.get("versions") or {}), "said": words.paragraphs(rows), **({"model": text} if text else {})}
        page = self.j.store.save_page(book["id"], day, doc=doc, why="tidied")
        if text and (asked or not page["edited"]):
            page = self.text_as(book, day, "model")
            self.told(book, page)
        elif asked:
            fail(409, "nothing_better")
        return page

    # ------------------------------------------------------------------ to look at
    def html(self, book, day, page=None, source=None):
        page = page or self.current(book, day)
        source = source or (lambda e, w: f"/api/journal/entries/{e['id']}/image?v={e['sha256'][:10]}&w={w}")
        return web_page.day_html(page["doc"], self.j.store.entries(book["id"], day, deleted=True), source, self.places, voice=lambda e: f"/api/journal/entries/{e['id']}/file?v={e['sha256'][:10]}")

    def view(self, book, day):
        page = self.j.store.page(book["id"], day)
        if page is None:
            return None
        doc, new = page["doc"], self.fresh(book, day, page)
        versions = doc.get("versions") or {}
        return {"book": book["id"], "day": day, "uri": f"hoard://hermes/page/{book['id']}~{day}", "state": page["state"], "edited": page["edited"], "revision": page["revision"], "updated_ts": page["updated_ts"],
                "title": doc.get("title", ""), "doc": {k: doc.get(k) for k in ("title", "hero", "blocks", "captions", "left", "text_by", "names", "voices", "turn")},
                "versions": [k for k in ("said", "model") if versions.get(k)], "tidied": doc.get("tidied"), "fresh": new, "back": self.j.store.steps_back(book["id"], day),
                "html": self.html(book, day, page) if doc else ""}
