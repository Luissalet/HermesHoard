"""Files kept with a trip: boarding passes, tickets, vouchers, a photo of a door code.

A file belongs to the trip or to one of its segments (then it follows the segment when it moves to another trip). The
bytes live in ``<data>/trip-files/<sha256><suffix>``; the table only names them, so the same file added twice is stored
once. The table is created on demand, outside the numbered migrations: a copy of the app that does not know it opens the
same database without noticing.
"""

from __future__ import annotations

import hashlib
import mimetypes
import re
import threading
from functools import lru_cache
from pathlib import Path
from typing import Any, Optional

from ..errors import PhileasError
from ..hoard_link.ids import new_id

MAX_BYTES = 40 * 1024 * 1024
MIMES = {".pdf": "application/pdf", ".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".webp": "image/webp",
         ".gif": "image/gif", ".heic": "image/heic", ".avif": "image/avif", ".svg": "image/svg+xml", ".txt": "text/plain", ".md": "text/markdown",
         ".html": "text/html", ".pkpass": "application/vnd.apple.pkpass", ".ics": "text/calendar", ".gpx": "application/gpx+xml"}
MAGIC = ((b"%PDF-", ".pdf"), (b"\x89PNG", ".png"), (b"\xff\xd8\xff", ".jpg"), (b"GIF8", ".gif"))
SHOWN = ("application/pdf", "image/png", "image/jpeg", "image/webp", "image/gif", "image/avif", "text/plain", "text/markdown")

DRAWING = threading.Lock()                # the PDF library is not safe across threads

SCHEMA = """CREATE TABLE IF NOT EXISTS trip_files (
  id TEXT PRIMARY KEY,
  trip_id TEXT REFERENCES trips(id) ON DELETE CASCADE,
  segment_id TEXT REFERENCES segments(id) ON DELETE SET NULL,
  name TEXT NOT NULL,
  mime TEXT NOT NULL,
  bytes INTEGER NOT NULL,
  sha256 TEXT NOT NULL,
  suffix TEXT NOT NULL,
  source TEXT NOT NULL DEFAULT '',
  created_ts REAL NOT NULL
)"""


def _clean_name(name: str) -> str:
    name = re.sub(r"[\\/\x00-\x1f]+", " ", str(name or "")).strip(" .")
    return name[:160]


@lru_cache(maxsize=256)
def page_count(path: Path) -> int:
    """Pages of a PDF, or 0 when they cannot be drawn here: the browser opens the file itself then."""
    try:
        import pypdfium2
        with DRAWING:
            document = pypdfium2.PdfDocument(path)
            try:
                return len(document)
            finally:
                document.close()
    except Exception:  # noqa: BLE001 - a broken or locked PDF is still kept and offered as it is
        return 0


class TripFiles:
    def __init__(self, tstore: Any, folder: Path):
        self.t, self.db, self.folder = tstore, tstore.db, Path(folder)
        self.db.execute(SCHEMA)

    # ------------------------------------------------------------------ read
    def _view(self, row: Any) -> dict[str, Any]:
        r = dict(row)
        path = self.folder / (r["sha256"] + r["suffix"])
        return {"pages": page_count(path) if r["mime"] == "application/pdf" else 0, "id": r["id"], "trip_id": r["at_trip"], "segment_id": r["segment_id"], "name": r["name"], "mime": r["mime"], "bytes": r["bytes"],
                "source": r["source"], "created_ts": r["created_ts"], "url": f"/shipments/api/trip-files/{r['id']}",
                "opens": r["mime"] in SHOWN}

    _FROM = "SELECT f.*, coalesce(s.trip_id, f.trip_id) AS at_trip FROM trip_files f LEFT JOIN segments s ON s.id = f.segment_id "

    def of_trip(self, trip_id: str) -> list[dict[str, Any]]:
        return [self._view(r) for r in self.db.query(self._FROM + "WHERE coalesce(s.trip_id, f.trip_id) = ? ORDER BY f.created_ts, f.id", (trip_id,))]

    def of_segment(self, segment_id: str) -> list[dict[str, Any]]:
        return [self._view(r) for r in self.db.query(self._FROM + "WHERE f.segment_id = ? ORDER BY f.created_ts, f.id", (segment_id,))]

    def get(self, fid: str) -> dict[str, Any]:
        row = self.db.one(self._FROM + "WHERE f.id = ?", (fid,))
        if row is None:
            raise PhileasError("not_found", "That file is not here any more.")
        return {**self._view(row), "path": str(self.folder / (row["sha256"] + row["suffix"]))}

    def page(self, fid: str, number: int, width: int = 1240) -> Path:
        """One page of a PDF as an image: phones do not show a PDF inside a page, least of all without a network."""
        row = self.get(fid)
        if not 0 <= number < min(row["pages"], 40):
            raise PhileasError("not_found", "That page does not exist.")
        source = Path(row["path"])
        target = source.with_name(f"{source.stem}-{number}.png")
        if not target.exists():
            import pypdfium2
            with DRAWING:
                document = pypdfium2.PdfDocument(source)
                try:
                    sheet = document[number]
                    image = sheet.render(scale=min(4.0, width / max(1.0, sheet.get_width()))).to_pil()
                finally:
                    document.close()
            part = target.with_suffix(".part")
            image.convert("L" if image.convert("RGB").getcolors(256) else "RGB").save(part, "PNG", optimize=True)
            part.replace(target)
        return target

    # ------------------------------------------------------------------ write
    def add(self, data: bytes, name: str, *, trip: str = "", segment: str = "", mime: str = "", source: str = "") -> dict[str, Any]:
        if not data:
            raise PhileasError("invalid", "The file is empty.")
        if len(data) > MAX_BYTES:
            raise PhileasError("invalid", f"The file is larger than {MAX_BYTES // 1024 // 1024} MB.")
        trip_id = None
        if segment:
            trip_id = self.t.segment(segment).get("trip_id")
        elif trip:
            trip_id = self.t.find_trip(trip)["id"]
        else:
            raise PhileasError("invalid", "Say which trip or segment the file belongs to.")
        name = _clean_name(name) or "archivo"
        suffix = Path(name).suffix.lower()
        if suffix not in MIMES:
            suffix = next((s for head, s in MAGIC if data.startswith(head)), "") or (mimetypes.guess_extension(mime.split(";")[0].strip()) or "")
            if suffix not in MIMES:
                raise PhileasError("invalid", "That kind of file cannot be kept with a trip.", "PDF, images, text, calendar and wallet passes.")
            name += suffix
        sha = hashlib.sha256(data).hexdigest()
        same = self.db.one(self._FROM + "WHERE f.sha256 = ? AND coalesce(f.segment_id, '') = ? AND coalesce(s.trip_id, f.trip_id, '') = ?",
                           (sha, segment, trip_id or ""))
        if same is not None:
            return {**self._view(same), "existing": True}
        self.folder.mkdir(parents=True, exist_ok=True)
        target = self.folder / (sha + suffix)
        if not target.exists():
            part = target.with_suffix(".tmp")
            part.write_bytes(data)
            part.replace(target)
        fid = new_id("f")
        self.db.execute("INSERT INTO trip_files(id, trip_id, segment_id, name, mime, bytes, sha256, suffix, source, created_ts) VALUES (?,?,?,?,?,?,?,?,?,?)",
                        (fid, trip_id, segment or None, name, MIMES[suffix], len(data), sha, suffix, source[:300], self.t.clock()))
        return {**self._view(self.db.one(self._FROM + "WHERE f.id = ?", (fid,))), "existing": False}

    def add_path(self, path: str, *, name: str = "", **kw: Any) -> dict[str, Any]:
        source = Path(path).expanduser()
        if not source.is_file():
            raise PhileasError("not_found", "There is no file at that path.")
        if source.stat().st_size > MAX_BYTES:
            raise PhileasError("invalid", f"The file is larger than {MAX_BYTES // 1024 // 1024} MB.")
        title = _clean_name(name)
        if title and Path(title).suffix.lower() not in MIMES:
            title += source.suffix.lower()
        return self.add(source.read_bytes(), title or source.name, **kw)

    def update(self, fid: str, *, name: Optional[str] = None, segment: Optional[str] = None) -> dict[str, Any]:
        row = self.get(fid)
        if name is not None:
            clean = _clean_name(name)
            if not clean:
                raise PhileasError("invalid", "The file needs a name.")
            old = Path(row["name"]).suffix
            self.db.execute("UPDATE trip_files SET name = ? WHERE id = ?", (clean if Path(clean).suffix.lower() == old.lower() else clean + old, fid))
        if segment is not None:
            trip_id = self.t.segment(segment).get("trip_id") if segment else row["trip_id"]
            self.db.execute("UPDATE trip_files SET segment_id = ?, trip_id = ? WHERE id = ?", (segment or None, trip_id, fid))
        return self.get(fid)

    def delete(self, fid: str) -> dict[str, Any]:
        row = self.get(fid)
        self.db.execute("DELETE FROM trip_files WHERE id = ?", (fid,))
        path = Path(row["path"])
        if self.db.one("SELECT 1 FROM trip_files WHERE sha256 = ?", (path.stem,)) is None:
            path.unlink(missing_ok=True)
            for drawn in self.folder.glob(path.stem + "-*.png"):
                drawn.unlink(missing_ok=True)
        return {"deleted": fid, "name": row["name"]}

    def move_trip(self, old: str, new: str) -> None:
        self.db.execute("UPDATE trip_files SET trip_id = ? WHERE trip_id = ?", (new, old))
