"""The notebook's database and files.

What a phone sends is known by the id the phone gave it, so sending it twice leaves one entry. A photo or a recording
arrives in pieces and is put together only when it is whole and its sum matches.
"""
from __future__ import annotations

import hashlib
import json
import mimetypes
import os
import re
import threading
import time
import uuid
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

from fastapi import HTTPException

from phileas_hoard.hoard_link.sqlkit import Database

KINDS = ("photo", "voice", "text", "video")
DAY_STARTS = 4                          # one in the morning still belongs to the day before
MAX_BYTES = 600 * 1024 * 1024
IDENT = re.compile(r"[A-Za-z0-9_-]{8,64}\Z")
DAY = re.compile(r"\d{4}-\d{2}-\d{2}\Z")
SUFFIXES = {"image/jpeg": ".jpg", "image/png": ".png", "image/webp": ".webp", "image/heic": ".heic", "image/heif": ".heic", "image/avif": ".avif",
            "image/gif": ".gif", "audio/webm": ".webm", "audio/ogg": ".ogg", "audio/mp4": ".m4a", "audio/x-m4a": ".m4a", "audio/aac": ".aac",
            "audio/mpeg": ".mp3", "audio/wav": ".wav", "audio/x-wav": ".wav", "audio/amr": ".amr", "audio/3gpp": ".3gp",
            "video/mp4": ".mp4", "video/webm": ".webm", "video/quicktime": ".mov", "video/3gpp": ".3gp"}
MONTHS = {"es": "enero febrero marzo abril mayo junio julio agosto septiembre octubre noviembre diciembre".split(),
          "en": "January February March April May June July August September October November December".split()}

MIGRATIONS = ["""
CREATE TABLE books (
  id TEXT PRIMARY KEY, title TEXT NOT NULL, subtitle TEXT NOT NULL DEFAULT '', named INTEGER NOT NULL DEFAULT 0, trip_id TEXT NOT NULL DEFAULT '',
  cover TEXT NOT NULL DEFAULT '', options TEXT NOT NULL DEFAULT '{}', created_ts REAL NOT NULL, updated_ts REAL NOT NULL);
CREATE TABLE entries (
  id TEXT PRIMARY KEY, book_id TEXT NOT NULL REFERENCES books(id), kind TEXT NOT NULL,
  day TEXT NOT NULL, local TEXT NOT NULL, offset_min INTEGER NOT NULL DEFAULT 0, ts REAL NOT NULL, time_from TEXT NOT NULL DEFAULT '',
  text TEXT NOT NULL DEFAULT '', lat REAL, lon REAL, accuracy REAL, place TEXT NOT NULL DEFAULT '', place_from TEXT NOT NULL DEFAULT '',
  name TEXT NOT NULL DEFAULT '', sha256 TEXT NOT NULL DEFAULT '', suffix TEXT NOT NULL DEFAULT '', mime TEXT NOT NULL DEFAULT '', bytes INTEGER NOT NULL DEFAULT 0,
  media TEXT NOT NULL DEFAULT '', width INTEGER, height INTEGER, seconds REAL, peaks TEXT NOT NULL DEFAULT '[]',
  look TEXT NOT NULL DEFAULT '', heard TEXT NOT NULL DEFAULT '', star INTEGER NOT NULL DEFAULT 0, aside INTEGER NOT NULL DEFAULT 0,
  source TEXT NOT NULL DEFAULT '', edited TEXT NOT NULL DEFAULT '[]', created_ts REAL NOT NULL, updated_ts REAL NOT NULL, deleted_ts REAL);
CREATE INDEX entries_day ON entries(book_id, day, ts);
CREATE INDEX entries_sha ON entries(sha256);
CREATE TABLE pages (
  book_id TEXT NOT NULL REFERENCES books(id), day TEXT NOT NULL, state TEXT NOT NULL, doc TEXT NOT NULL, mark TEXT NOT NULL DEFAULT '',
  edited INTEGER NOT NULL DEFAULT 0, revision INTEGER NOT NULL DEFAULT 1, created_ts REAL NOT NULL, updated_ts REAL NOT NULL, decided_ts REAL,
  PRIMARY KEY (book_id, day));
CREATE TABLE page_history (
  id INTEGER PRIMARY KEY AUTOINCREMENT, book_id TEXT NOT NULL, day TEXT NOT NULL, state TEXT NOT NULL, doc TEXT NOT NULL, mark TEXT NOT NULL,
  edited INTEGER NOT NULL, ts REAL NOT NULL, why TEXT NOT NULL DEFAULT '');
CREATE INDEX page_history_day ON page_history(book_id, day, id);
"""]


def fail(status, code, **extra):
    raise HTTPException(status, detail={"code": code, **extra} if extra else code)


def new_id(prefix):
    return f"{prefix}_{uuid.uuid4().hex[:16]}"


def day_of(local):
    """The day a moment belongs to, by the clock of the place where it was."""
    return (datetime.fromisoformat(local[:19]) - timedelta(hours=DAY_STARTS)).date().isoformat()


def loads(text, empty):
    try:
        return json.loads(text) if text else empty
    except ValueError:
        return empty


def settle(folder):
    """A file moved into a folder outlives a power cut only once the folder is written too."""
    if os.name == "nt":
        return
    held = os.open(folder, os.O_RDONLY)
    try:
        os.fsync(held)
    finally:
        os.close(held)


class Store:
    def __init__(self, folder, clock=time.time):
        self.folder, self.clock = Path(folder), clock
        self.folder.mkdir(parents=True, exist_ok=True)
        self.media_dir, self.incoming, self.cache = self.folder / "media", self.folder / "incoming", self.folder / "cache"
        for path in (self.media_dir, self.incoming, self.cache):
            path.mkdir(exist_ok=True)
        # a phone lets go of its copy when this says it has it: by then it is on the disk, not on its way there
        self.db = Database(self.folder / "journal.db", migrations=MIGRATIONS, synchronous="FULL")
        self.lock = threading.RLock()

    def close(self):
        self.db.close()

    # ------------------------------------------------------------------ settings
    def setting(self, key, default=None):
        return self.db.get_setting(key, default)

    def set_setting(self, key, value):
        self.db.set_setting(key, value)

    # ------------------------------------------------------------------ books
    @staticmethod
    def _book(row):
        return None if row is None else {**dict(row), "options": loads(row["options"], {}), "named": bool(row["named"])}

    def books(self):
        return [self._book(r) for r in self.db.query("SELECT * FROM books ORDER BY created_ts")]

    def book(self, ident):
        found = self._book(self.db.one("SELECT * FROM books WHERE id = ?", (ident,)))
        if found is None:
            fail(404, "book_not_found")
        return found

    def add_book(self, title, *, trip_id="", named=False):
        now, ident = self.clock(), new_id("b")
        self.db.execute("INSERT INTO books(id, title, named, trip_id, created_ts, updated_ts) VALUES (?,?,?,?,?,?)", (ident, title, int(named), trip_id, now, now))
        return self.book(ident)

    def set_book(self, ident, **fields):
        self.book(ident)
        allowed = {k: v for k, v in fields.items() if k in ("title", "subtitle", "trip_id", "cover", "options", "named")}
        if "options" in allowed:
            allowed["options"] = json.dumps(allowed["options"], ensure_ascii=False)
        if allowed:
            self.db.execute(f"UPDATE books SET {', '.join(k + ' = ?' for k in allowed)}, updated_ts = ? WHERE id = ?", (*allowed.values(), self.clock(), ident))
        return self.book(ident)

    def spans(self):
        """First and last day of every book that has something."""
        return {r["book_id"]: (r["a"], r["b"]) for r in
                self.db.query("SELECT book_id, min(day) AS a, max(day) AS b FROM entries WHERE deleted_ts IS NULL GROUP BY book_id")}

    def book_for(self, day, trips=(), hint="", lang="es"):
        """The book a day goes to: the one asked for, the trip of those days, the notebook in use, or a new one."""
        if hint and self.db.one("SELECT 1 FROM books WHERE id = ?", (hint,)):
            return self.book(hint)
        with self.lock:
            books, spans, when = self.books(), self.spans(), date.fromisoformat(day)
            near = lambda a, b, slack: a and b and date.fromisoformat(a) - timedelta(days=slack) <= when <= date.fromisoformat(b) + timedelta(days=slack)  # noqa: E731
            for slack in (0, 1):
                for trip in trips:
                    if near(trip.get("start_date"), trip.get("end_date") or trip.get("start_date"), slack):
                        known = next((b for b in books if b["trip_id"] == trip["id"]), None)
                        if known:
                            return known
                        # a notebook opened before the booking arrived becomes the notebook of the trip
                        loose = next((b for b in books if not b["trip_id"] and b["id"] in spans and near(*spans[b["id"]], 3)), None)
                        if loose:
                            return self.set_book(loose["id"], trip_id=trip["id"], **({} if loose["named"] else {"title": trip.get("title") or loose["title"]}))
                        return self.add_book(trip.get("title") or day, trip_id=trip["id"])
            close = [b for b in books if b["id"] in spans and near(*spans[b["id"]], 3)]
            if close:
                return max(close, key=lambda b: spans[b["id"]][1])
            empty = [b for b in books if b["id"] not in spans and self.clock() - b["created_ts"] < 60 * 86400 and not b["trip_id"]]
            if empty:
                return empty[-1]
            month = MONTHS["en" if lang == "en" else "es"][when.month - 1]
            return self.add_book(f"{month.capitalize()} {'' if lang == 'en' else 'de '}{when.year}")

    # ------------------------------------------------------------------ entries
    @staticmethod
    def entry_row(row):
        if row is None:
            return None
        out = dict(row)
        out.update(look=loads(row["look"], {}), heard=loads(row["heard"], {}), peaks=loads(row["peaks"], []), edited=loads(row["edited"], []),
                   star=bool(row["star"]), aside=bool(row["aside"]))
        return out

    def entry(self, ident, deleted=False):
        row = self.entry_row(self.db.one("SELECT * FROM entries WHERE id = ?", (ident,)))
        if row is None or (row["deleted_ts"] and not deleted):
            fail(404, "entry_not_found")
        return row

    def entries(self, book_id="", day="", *, deleted=False):
        where, args = ["1 = 1"], []
        for name, value in (("book_id", book_id), ("day", day)):
            if value:
                where.append(f"{name} = ?")
                args.append(value)
        if not deleted:
            where.append("deleted_ts IS NULL")
        return [self.entry_row(r) for r in self.db.query(f"SELECT * FROM entries WHERE {' AND '.join(where)} ORDER BY ts, created_ts, id", args)]

    def put_entry(self, ident, body, *, trips=(), lang="es"):
        """Create the entry or bring it up to date with what the phone says now. What was corrected here stays corrected."""
        if not IDENT.match(ident):
            fail(422, "invalid_id")
        kind = body.get("kind")
        if kind not in KINDS:
            fail(422, "invalid_kind")
        try:
            local = datetime.fromisoformat(str(body["local"])[:19]).isoformat(timespec="seconds")
            offset = max(-840, min(840, int(body.get("offset") or 0)))
        except (KeyError, TypeError, ValueError):
            fail(422, "invalid_time")
        ts = datetime.fromisoformat(local).replace(tzinfo=timezone(timedelta(minutes=offset))).timestamp()
        number = lambda key, low, high: float(body[key]) if isinstance(body.get(key), (int, float)) and low <= body[key] <= high else None  # noqa: E731
        lat, lon = number("lat", -90, 90), number("lon", -180, 180)
        if lat is None or lon is None:
            lat = lon = None
        fields = {"kind": kind, "day": day_of(local), "local": local, "offset_min": offset, "ts": ts, "time_from": str(body.get("time_from") or "")[:20],
                  "text": str(body.get("text") or "")[:20000], "lat": lat, "lon": lon, "accuracy": number("accuracy", 0, 1e6),
                  "place_from": str(body.get("place_from") or "")[:20] if lat is not None else "", "name": re.sub(r"[\\/\x00-\x1f]+", " ", str(body.get("name") or ""))[:160],
                  "seconds": number("seconds", 0, 86400), "peaks": json.dumps([round(float(p), 3) for p in (body.get("peaks") or [])[:400] if isinstance(p, (int, float))]),
                  "source": str(body.get("source") or "")[:40]}
        with self.lock:
            now, old = self.clock(), self.entry_row(self.db.one("SELECT * FROM entries WHERE id = ?", (ident,)))
            if old is None:
                book = self.book_for(fields["day"], trips, str(body.get("book") or ""), lang)
                fields.update(id=ident, book_id=book["id"], created_ts=now, updated_ts=now, media="" if kind == "text" else "waiting",
                              heard=json.dumps({"state": "waiting"}) if kind == "voice" else "")
                self.db.insert("entries", fields)
            else:
                keep = set(old["edited"]) | {k for k in ("lat", "lon", "place_from", "accuracy") if fields["lat"] is None}
                if old["time_from"] == "photo" and fields["time_from"] != "photo":
                    keep |= {"day", "local", "offset_min", "ts", "time_from"}
                changed = {k: v for k, v in fields.items() if k not in keep and k != "kind"}
                if old["media"] in ("ready", "reduced") and not self.whole(old):
                    changed.update(media="waiting", look="")                   # the file went (a disk put back from a copy): ask for it again
                self.db.execute(f"UPDATE entries SET {', '.join(k + ' = ?' for k in changed)}, updated_ts = ? WHERE id = ?", (*changed.values(), now, ident))
        return self.entry(ident, deleted=True)

    def update_entry(self, ident, *, person=False, **fields):
        """``person``: what they change by hand is not overwritten by what the phone sends later."""
        row = self.entry(ident, deleted=True)
        allowed = {k: v for k, v in fields.items() if k in ("text", "place", "place_from", "lat", "lon", "star", "aside", "local", "day", "ts", "offset_min", "time_from",
                                                              "look", "heard", "seconds", "width", "height", "sha256", "suffix", "mime", "bytes", "media", "deleted_ts", "book_id", "peaks")}
        for key in ("look", "heard", "peaks"):
            if key in allowed and not isinstance(allowed[key], str):
                allowed[key] = json.dumps(allowed[key], ensure_ascii=False)
        if person:
            allowed["edited"] = json.dumps(sorted(set(row["edited"]) | (set(allowed) - {"star", "aside", "deleted_ts", "book_id"})))
        if allowed:
            self.db.execute(f"UPDATE entries SET {', '.join(k + ' = ?' for k in allowed)}, updated_ts = ? WHERE id = ?", (*allowed.values(), self.clock(), ident))
        return self.entry(ident, deleted=True)

    def move_time(self, ident, local):
        row = self.entry(ident)
        try:
            when = datetime.fromisoformat(str(local)[:19])
        except ValueError:
            fail(422, "invalid_time")
        zone = timezone(timedelta(minutes=row["offset_min"]))
        text = when.isoformat(timespec="seconds")
        return self.update_entry(ident, person=True, local=text, day=day_of(text), ts=when.replace(tzinfo=zone).timestamp(), time_from="person")

    # ------------------------------------------------------------------ files
    def have(self, ident, part):
        path = self.incoming / f"{ident}.{part}"
        return path.stat().st_size if path.exists() else 0

    def path(self, entry):
        return self.media_dir / (entry["sha256"] + entry["suffix"]) if entry["sha256"] else None

    def whole(self, row):
        """Whether the file this row speaks of is really here, with all its bytes."""
        path = self.path(row)
        try:
            return row["kind"] == "text" or path is not None and path.stat().st_size == row["bytes"]
        except OSError:
            return False

    def missing(self, idents):
        """Of what a phone sent before, what is not here any more."""
        out = []
        for ident in idents:
            row = self.entry_row(self.db.one("SELECT * FROM entries WHERE id = ?", (ident,)))
            if row is None or not (row["deleted_ts"] or (row["media"] in ("", "ready") and self.whole(row))):
                out.append(ident)
        return out

    def add_piece(self, ident, part, offset, data, *, size, sha="", mime="", name=""):
        """A piece of the file. Answers how much is here; ``complete`` when the file is whole and in its place."""
        row = self.entry(ident, deleted=True)
        if part not in ("original", "reduced") or row["kind"] == "text":
            fail(422, "invalid_part")
        if not 0 < size <= MAX_BYTES or offset < 0:
            fail(422, "invalid_size")
        if row["media"] == "ready" or (part == "reduced" and row["media"] == "reduced"):
            return {"have": size, "complete": True}                            # it was already here: the answer got lost on the way
        path = self.incoming / f"{ident}.{part}"
        with self.lock:
            have = path.stat().st_size if path.exists() else 0
            if have > size:                                                     # another file under the same id: start again
                path.unlink()
                have = 0
            if offset > have:
                return {"have": have, "complete": False}
            fresh = data[have - offset:size - offset]
            if fresh:
                with path.open("ab") as out:
                    out.write(fresh)
                have += len(fresh)
            if have < size:
                return {"have": have, "complete": False}
            digest = hashlib.sha256()
            with path.open("rb+") as source:
                while block := source.read(1024 * 1024):
                    digest.update(block)
                os.fsync(source.fileno())
            total = digest.hexdigest()
            if sha and total != sha.lower():
                path.unlink()
                return {"have": 0, "complete": False, "damaged": True}
            mime = (mime or "").split(";")[0].strip().lower()
            suffix = SUFFIXES.get(mime) or Path(name or row["name"]).suffix.lower() or mimetypes.guess_extension(mime) or ".bin"
            if not re.fullmatch(r"\.[a-z0-9]{1,8}", suffix):
                suffix = ".bin"
            target = self.media_dir / (total + suffix)
            if target.exists() and target.stat().st_size == size:
                path.unlink()
            else:
                path.replace(target)
                settle(self.media_dir)
            old = self.path(row)
            self.update_entry(ident, sha256=total, suffix=suffix, mime=mime or mimetypes.guess_type("x" + suffix)[0] or "", bytes=size,
                              media="ready" if part == "original" else "reduced", look="" if row["kind"] in ("photo", "video") else row["look"])
            if old and old != target:
                self.forget_file(row["sha256"], old)
            if part == "original":
                (self.incoming / f"{ident}.reduced").unlink(missing_ok=True)
        return {"have": size, "complete": True}

    def forget_file(self, sha, path):
        if self.db.one("SELECT 1 FROM entries WHERE sha256 = ?", (sha,)) is None:
            path.unlink(missing_ok=True)
            for copy in self.cache.glob(sha + "-*"):
                copy.unlink(missing_ok=True)

    def add_file(self, source, **body):
        """A file that is already on this computer (an agent, another app)."""
        source = Path(source).expanduser()
        if not source.is_file():
            fail(404, "file_not_found")
        data = source.read_bytes()
        ident = body.pop("id", "") or new_id("e")
        entry = self.put_entry(ident, body, trips=body.pop("trips", ()))
        mime = mimetypes.guess_type(source.name)[0] or ""
        self.add_piece(ident, "original", 0, data, size=len(data), mime=mime, name=source.name)
        return self.entry(entry["id"])

    # ------------------------------------------------------------------ pages
    @staticmethod
    def _page(row):
        return None if row is None else {**dict(row), "doc": loads(row["doc"], {}), "edited": bool(row["edited"])}

    def page(self, book_id, day):
        return self._page(self.db.one("SELECT * FROM pages WHERE book_id = ? AND day = ?", (book_id, day)))

    def pages(self, book_id=""):
        rows = self.db.query("SELECT * FROM pages WHERE book_id = ? ORDER BY day", (book_id,)) if book_id else self.db.query("SELECT * FROM pages ORDER BY day")
        return [self._page(r) for r in rows]

    def save_page(self, book_id, day, *, doc=None, state=None, mark=None, edited=None, why=""):
        """Every change keeps what there was, so anything can be undone."""
        with self.lock:
            now, old = self.clock(), self.page(book_id, day)
            if old is None:
                self.db.insert("pages", {"book_id": book_id, "day": day, "state": state or "proposed", "doc": json.dumps(doc or {}, ensure_ascii=False), "mark": mark or "",
                                         "edited": int(bool(edited)), "created_ts": now, "updated_ts": now})
                return self.page(book_id, day)
            self.db.insert("page_history", {"book_id": book_id, "day": day, "state": old["state"], "doc": json.dumps(old["doc"], ensure_ascii=False), "mark": old["mark"],
                                            "edited": int(old["edited"]), "ts": now, "why": why})
            fields = {k: v for k, v in (("doc", None if doc is None else json.dumps(doc, ensure_ascii=False)), ("state", state), ("mark", mark),
                                        ("edited", None if edited is None else int(edited))) if v is not None}
            if state and state != "proposed":
                fields["decided_ts"] = now
            self.db.execute(f"UPDATE pages SET {', '.join(k + ' = ?' for k in fields)}{',' if fields else ''} revision = revision + 1, updated_ts = ? WHERE book_id = ? AND day = ?",
                            (*fields.values(), now, book_id, day))
        return self.page(book_id, day)

    def undo_page(self, book_id, day):
        with self.lock:
            last = self.db.one("SELECT * FROM page_history WHERE book_id = ? AND day = ? ORDER BY id DESC LIMIT 1", (book_id, day))
            if last is None:
                fail(409, "nothing_to_undo")
            self.db.execute("UPDATE pages SET state = ?, doc = ?, mark = ?, edited = ?, revision = revision + 1, updated_ts = ? WHERE book_id = ? AND day = ?",
                            (last["state"], last["doc"], last["mark"], last["edited"], self.clock(), book_id, day))
            self.db.execute("DELETE FROM page_history WHERE id = ?", (last["id"],))
        return self.page(book_id, day)

    def steps_back(self, book_id, day):
        return int(self.db.scalar("SELECT count(*) FROM page_history WHERE book_id = ? AND day = ?", (book_id, day), 0) or 0)
