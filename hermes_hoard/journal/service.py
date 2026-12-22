"""The notebook at work: takes what the phone sends, reads the photos, listens to the recordings and prepares the pages.

One quiet thread does everything that takes time. Whatever fails there is tried again later and never gets in the way of
the phone, which only needs :meth:`Journal.store` to say that something arrived whole.
"""
from __future__ import annotations

import logging
import threading
import time
from pathlib import Path

from . import media, voice
from .book import Books
from .pages import Pages
from .store import Store, day_of, fail
from .trips import Trips, days_of

log = logging.getLogger("hermes.journal")
EVERY_S = 30.0


class Journal:
    def __init__(self, data_dir, modules, clock=time.time):
        self.folder, self.clock = Path(data_dir) / "journal", clock
        self.trips = Trips(modules)
        self._store, self._opening = None, threading.Lock()
        self._wake, self._stop, self._thread = threading.Event(), threading.Event(), None
        self.silent_until = 0.0                         # the speech service was not there: ask again then
        self.on_page = []                               # who wants to know that a page is ready or decided
        self.pages = Pages(self)
        self.books = Books(self)
        self.chores = [self.pages.nightly]              # what else the thread looks after

    @property
    def store(self):
        with self._opening:
            if self._store is None:
                self._store = Store(self.folder, self.clock)
        return self._store

    # ------------------------------------------------------------------ life
    def start(self):
        if (self.folder / "journal.db").exists():
            self.wake()

    def wake(self):
        if self._stop.is_set():
            return
        if self._thread is None or not self._thread.is_alive():
            self._thread = threading.Thread(target=self._run, name="hermes-journal", daemon=True)
            self._thread.start()
        self._wake.set()

    def close(self):
        self._stop.set()
        self._wake.set()
        if self._thread is not None:
            self._thread.join(5)
        self.pages.places.close()
        if self._store is not None:
            self._store.close()
            self._store = None

    def _run(self):
        while not self._stop.is_set():
            self._wake.clear()
            try:
                more = self.work()
            except Exception:  # noqa: BLE001 - the next turn tries again
                log.warning("notebook work failed", exc_info=True)
                more = False
            if not more:
                self._wake.wait(EVERY_S)

    def work(self):
        """One piece of pending work; true when there may be more."""
        row = self.store.db.one("SELECT id FROM entries WHERE look = '' AND kind = 'photo' AND media IN ('ready', 'reduced') AND deleted_ts IS NULL ORDER BY media DESC, ts LIMIT 1")
        if row:
            self.read_photo(row["id"])
            return True
        if self.clock() >= self.silent_until:
            row = self.store.db.one("SELECT id FROM entries WHERE kind = 'voice' AND media = 'ready' AND deleted_ts IS NULL AND json_extract(heard, '$.state') = 'waiting' ORDER BY ts LIMIT 1")
            if row:
                return self.listen(row["id"])
        for chore in self.chores:
            chore()
        return False

    # ------------------------------------------------------------------ photos
    def read_photo(self, ident):
        entry = self.store.entry(ident, deleted=True)
        path, changes = self.store.path(entry), {}
        try:
            said = media.facts(path)
            changes.update(width=said["width"], height=said["height"])
            if entry["media"] == "ready":                               # a reduced copy no longer carries what the camera wrote
                if "lat" in said and self.keeps_places() and not {"lat", "lon"} & set(entry["edited"]) and entry["place_from"] != "photo":
                    changes.update(lat=said["lat"], lon=said["lon"], place_from="photo")
                if "local" in said and entry["time_from"] not in ("photo", "person"):
                    offset = said.get("offset", entry["offset_min"])
                    from datetime import datetime, timedelta, timezone
                    changes.update(local=said["local"], offset_min=offset, day=day_of(said["local"]), time_from="photo",
                                   ts=datetime.fromisoformat(said["local"]).replace(tzinfo=timezone(timedelta(minutes=offset))).timestamp())
            changes["look"] = {**media.look(path), "camera": said.get("camera", "")}
            for width in (640, 1280):
                media.copy(path, self.store.cache, entry["sha256"], width)
        except Exception as exc:  # noqa: BLE001 - kept as it came, and not chosen for a page
            changes["look"] = {"unreadable": f"{type(exc).__name__}"[:80]}
        self.store.update_entry(ident, **changes)

    def image(self, ident, width):
        entry = self.store.entry(ident, deleted=True)
        path = self.store.path(entry)
        if path is None or entry["kind"] != "photo":
            fail(404, "no_image")
        out = media.copy(path, self.store.cache, entry["sha256"], width)
        if out is None:
            fail(404, "no_image")
        return out

    def keeps_places(self):
        return self.store.setting("places", True) is not False

    # ------------------------------------------------------------------ recordings
    def names(self, entry):
        """Proper names of these days, so that the service writes them well."""
        book = self.store.book(entry["book_id"])
        out = [book["title"], *(self.store.setting("names", []) or [])]
        for s in self.trips.segments(book["trip_id"]):
            out += [s.get("provider") or "", s.get("to_city") or "", s.get("from_city") or "", s.get("to_name") or ""]
        return [n for n in out if n]

    def listen(self, ident):
        entry = self.store.entry(ident, deleted=True)
        try:
            heard = voice.transcribe(self.store.path(entry), entry["mime"], self.trips.lang(), self.names(entry))
        except voice.Away as exc:
            self.silent_until = self.clock() + 180
            log.info("speech service not available: %s", exc)
            return False
        except Exception as exc:  # noqa: BLE001 - this recording cannot be read; the others can
            self.store.update_entry(ident, heard={"state": "failed", "error": str(exc)[:200]})
            return True
        changes = {"heard": {"state": "done", **heard}}
        if "text" not in entry["edited"] and not entry["text"]:
            changes["text"] = heard["text"]
        self.store.update_entry(ident, **changes)
        return True

    # ------------------------------------------------------------------ what the pages show
    def view(self, e):
        out = {k: e[k] for k in ("id", "kind", "day", "local", "offset_min", "ts", "text", "place", "lat", "lon", "seconds", "star", "aside", "source", "width", "height", "name", "bytes")}
        out["uri"] = "hoard://hermes/note/" + e["id"]
        out["media"] = e["media"]
        if e["kind"] == "photo" and e["sha256"]:
            out["image"] = f"/api/journal/entries/{e['id']}/image?v={e['sha256'][:10]}"
            out["readable"] = "unreadable" not in e["look"]
        if e["kind"] in ("voice", "video") and e["sha256"]:
            out["file"] = f"/api/journal/entries/{e['id']}/file?v={e['sha256'][:10]}"
        if e["kind"] == "voice":
            out["heard"] = {"state": e["heard"].get("state", "waiting"), "text": e["heard"].get("text", "")}
            out["peaks"] = e["peaks"]
        return out

    def book_view(self, book, spans=None):
        first, last = (spans or self.store.spans()).get(book["id"], ("", ""))
        trip = next((t for t in self.trips.all() if t["id"] == book["trip_id"]), None) if book["trip_id"] else None
        return {**{k: book[k] for k in ("id", "title", "subtitle", "trip_id", "cover", "options")}, "uri": "hoard://hermes/notebook/" + book["id"],
                "start": min(x for x in (first, (trip or {}).get("start_date") or first) if x) if first or trip else "",
                "end": max(last, (trip or {}).get("end_date") or ""), "trip": {"id": trip["id"], "title": trip["title"]} if trip else None}

    def current(self, books):
        """The notebook in use: the one that covers today, else the one touched last."""
        if not books:
            return None
        today = day_of(time.strftime("%Y-%m-%dT%H:%M:%S", time.localtime(self.clock())))
        live = [b for b in books if b["start"] and b["start"] <= today <= (b["end"] or b["start"])]
        return max(live or books, key=lambda b: (b["end"] or "", b["start"] or ""))

    def there(self):
        """Whether anybody has used it: looking at the home page does not open a notebook."""
        return self._store is not None or (self.folder / "journal.db").exists()

    def state(self, book_id=""):
        today = day_of(time.strftime("%Y-%m-%dT%H:%M:%S", time.localtime(self.clock())))
        if not self.there():
            return {"ok": True, "now": self.clock(), "today": today, "lang": self.trips.lang(), "book": None, "books": [], "days": [], "places": True, "listening": False}
        spans = self.store.spans()
        books = [self.book_view(b, spans) for b in self.store.books()]
        book = next((b for b in books if b["id"] == book_id), None) or self.current(books)
        days = {}
        if book:
            for r in self.store.db.query("SELECT day, sum(kind = 'photo') AS photos, sum(kind = 'voice') AS voices, sum(kind = 'text') AS texts, max(updated_ts) AS updated FROM entries "
                                         "WHERE book_id = ? AND deleted_ts IS NULL GROUP BY day", (book["id"],)):
                days[r["day"]] = dict(r)
            for page in self.store.pages(book["id"]):
                row = days.setdefault(page["day"], {"day": page["day"], "photos": 0, "voices": 0, "texts": 0})
                row["page"] = {"state": page["state"], "title": page["doc"].get("title", ""), "revision": page["revision"], "edited": page["edited"]}
            if book["trip"]:
                for day in days_of(next(t for t in self.trips.all() if t["id"] == book["trip_id"])):
                    if day <= today:
                        days.setdefault(day, {"day": day, "photos": 0, "voices": 0, "texts": 0})
        return {"ok": True, "now": self.clock(), "today": today, "lang": self.trips.lang(), "book": book, "books": books, "days": [days[d] for d in sorted(days)],
                "places": self.keeps_places(), "listening": self.clock() >= self.silent_until}

    def book_of_day(self, day, book_id=""):
        """The notebook that has that day, without opening a new one."""
        if book_id:
            return self.store.book(book_id)
        row = self.store.db.one("SELECT book_id, max(ts) FROM entries WHERE day = ? AND deleted_ts IS NULL GROUP BY book_id ORDER BY max(ts) DESC LIMIT 1", (day,))
        if row:
            return self.store.book(row["book_id"])
        books = [self.book_view(b) for b in self.store.books()]
        found = next((b for b in books if b["start"] and b["start"] <= day <= (b["end"] or b["start"])), None) or self.current(books)
        return self.store.book(found["id"]) if found else None

    def day(self, day, book_id=""):
        book = self.book_of_day(day, book_id)
        if book is None:
            return {"ok": True, "day": day, "book": None, "entries": [], "bookings": [], "page": None}
        return {"ok": True, "day": day, "book": self.book_view(book), "entries": [self.view(e) for e in self.store.entries(book["id"], day)],
                "bookings": self.trips.bookings(book["trip_id"], day, self.trips.lang()), "page": self.page_view(book, day)}

    def page_view(self, book, day):
        return self.pages.view(book, day)


def install(app, modules, data_dir, proposals=None):
    from . import api, web
    from .family import Family
    journal = Journal(data_dir, modules)
    journal.family = Family(journal)
    if proposals is not None:
        journal.family.propose(proposals)
    app.state.journal = journal
    api.install(app, journal)
    web.install(app, journal)
    return journal
