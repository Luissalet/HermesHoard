"""Names of places and the outline of the land, kept with the app: nothing is asked outside.

``atlas/places.xz`` comes from GeoNames (CC BY 4.0) and Natural Earth (public domain); ``scripts/build_notebook_places.py``
makes it. It is unpacked once into the notebook's cache.
"""
from __future__ import annotations

import lzma
import math
import sqlite3
import threading
import unicodedata
from pathlib import Path

PACKED = Path(__file__).resolve().parent / "atlas" / "places.xz"
UNIT, TILE = 10000, 5
FAR_KM = 25.0


def fold(text):
    return "".join(c for c in unicodedata.normalize("NFD", str(text or "").casefold()) if not unicodedata.combining(c)).strip()


def km(lat1, lon1, lat2, lon2):
    a = math.sin(math.radians(lat2 - lat1) / 2) ** 2 + math.cos(math.radians(lat1)) * math.cos(math.radians(lat2)) * math.sin(math.radians(lon2 - lon1) / 2) ** 2
    return 12742 * math.asin(min(1.0, math.sqrt(a)))


def reach(pop):
    """How far from its middle a town still is that town."""
    return 1.2 + .0065 * math.sqrt(max(0, pop))


def unpack(data):
    """The lines of a tile, as ``[(lon, lat), …]``."""
    out, at, size = [], 0, len(data)

    def number():
        nonlocal at
        shift = value = 0
        while True:
            byte = data[at]
            at += 1
            value |= (byte & 127) << shift
            if byte < 128:
                return (value >> 1) ^ -(value & 1)
            shift += 7
    while at < size:
        x = y = 0
        line = []
        for _ in range(number()):
            x += number()
            y += number()
            line.append((x / UNIT, y / UNIT))
        out.append(line)
    return out


class Places:
    def __init__(self, cache):
        self.cache, self.lock, self.db = Path(cache), threading.Lock(), None

    def _open(self):
        with self.lock:
            if self.db is None:
                if not PACKED.exists():
                    return None
                path = self.cache / f"places-{PACKED.stat().st_size}.db"
                if not path.exists():
                    self.cache.mkdir(parents=True, exist_ok=True)
                    part = path.with_suffix(".part")
                    part.write_bytes(lzma.decompress(PACKED.read_bytes()))
                    db = sqlite3.connect(part)
                    db.execute("CREATE INDEX towns_cell ON towns(cell, pop)")
                    db.execute("CREATE TABLE names(fold TEXT, town INTEGER)")
                    db.executemany("INSERT INTO names VALUES (?,?)", [(f, r[0]) for r in db.execute("SELECT rowid, name, es, en FROM towns").fetchall() for f in {fold(n) for n in r[1:] if n}])
                    db.execute("CREATE INDEX names_fold ON names(fold)")
                    db.commit()
                    db.close()
                    part.replace(path)
                    for old in self.cache.glob("places-*.db"):
                        if old != path:
                            old.unlink(missing_ok=True)
                self.db = sqlite3.connect(f"file:{path}?mode=ro", uri=True, check_same_thread=False)
            return self.db

    def rows(self, sql, args=()):
        db = self._open()
        if db is None:
            return []
        with self.lock:
            return db.execute(sql, args).fetchall()

    def close(self):
        with self.lock:
            if self.db is not None:
                self.db.close()
                self.db = None

    def towns(self, south, west, north, east, limit=400, least=0):
        """``[(lat, lon, names, population)]``, the largest first."""
        out = []
        for row in range(math.floor(south), math.floor(north) + 1):
            for r in self.rows("SELECT lat, lon, name, es, en, country, region, pop FROM towns WHERE cell BETWEEN ? AND ? AND pop >= ? ORDER BY pop DESC LIMIT 3000",
                               ((row + 90) * 360 + math.floor(west) + 180, (row + 90) * 360 + math.floor(east) + 180, least)):
                lat, lon = r[0] / UNIT, r[1] / UNIT
                if south <= lat <= north and west <= lon <= east:
                    out.append((lat, lon, {"name": r[2], "es": r[3], "en": r[4], "country": r[5], "region": r[6]}, r[7]))
        return sorted(out, key=lambda t: -t[3])[:limit]

    @staticmethod
    def said(names, lang):
        return names.get("en" if lang == "en" else "es") or names["name"]

    def at(self, lat, lon, lang="es"):
        """``{"name", "exact", "km", "country"}`` of the town there, or the nearest one; ``None`` far from everything."""
        side = FAR_KM / 111
        wide = side / max(.05, math.cos(math.radians(lat)))
        best, around = None, []
        for t in self.towns(lat - side, lon - wide, lat + side, lon + wide, limit=4000):
            far = km(lat, lon, t[0], t[1])
            mark = far / reach(t[3])
            around.append((mark, far, t))
            if best is None or mark < best[0]:
                best = (mark, far, t)
        if best is None:
            return None
        # a quarter inside a big city is that city; a town at its edge is itself
        whole = [a for a in around if a[0] < .5 and a[2][3] > 10 * best[2][3]]
        if whole:
            best = max(whole, key=lambda a: a[2][3])
        mark, far, town = best
        if mark > 1 and far > FAR_KM:
            return None
        return {"name": self.said(town[2], lang), "exact": mark <= 1, "km": round(far, 1), "country": town[2]["country"], "lat": town[0], "lon": town[1]}

    def called(self, name, country=""):
        """Every town with that name, the most populated first."""
        wanted = fold(name)
        if not wanted:
            return []
        found = self.rows("SELECT t.lat, t.lon, t.name, t.es, t.country, t.pop FROM names n JOIN towns t ON t.rowid = n.town WHERE n.fold = ? ORDER BY t.pop DESC LIMIT 24", (wanted,))
        found = [r for r in found if not country or r[4] == country.upper()] or found
        # the name with the accents a booking leaves out
        return [{"lat": r[0] / UNIT, "lon": r[1] / UNIT, "name": next((n for n in (r[3], r[2]) if fold(n) == wanted), name), "pop": r[5]} for r in found]

    def find(self, name, country="", near=()):
        """The town a booking means: there is a Cáceres in Brazil too, so the one closest to where one was wins."""
        found = self.called(name, country)
        if not found:
            return None
        best = min(found, key=lambda t: min(km(t["lat"], t["lon"], a, b) for a, b in near) - 40 * math.log10(t["pop"] + 10)) if near else found[0]
        return {k: best[k] for k in ("lat", "lon", "name")}

    def journey(self, start, end, near=()):
        """Both ends of a journey, each ``(name, country)``: of all the towns with those names, the pair that makes sense."""
        some, others = self.called(*start), self.called(*end)
        if not some or not others:
            return None
        cost = lambda a, b: (km(a["lat"], a["lon"], b["lat"], b["lon"]) - 40 * (math.log10(a["pop"] + 10) + math.log10(b["pop"] + 10))  # noqa: E731
                             + (min(km(t["lat"], t["lon"], x, y) for t in (a, b) for x, y in near) if near else 0))
        pair = min(((a, b) for a in some for b in others), key=lambda p: cost(*p))
        return [{k: t[k] for k in ("lat", "lon", "name")} for t in pair]

    def shapes(self, layer, south, west, north, east):
        out = []
        for (data,) in self.rows("SELECT data FROM shapes WHERE layer = ? AND col BETWEEN ? AND ? AND row BETWEEN ? AND ?",
                                 (layer, math.floor(west / TILE), math.floor(east / TILE), math.floor(south / TILE), math.floor(north / TILE))):
            out += unpack(data)
        return out

    def sea_only(self, south, west, north, east):
        return not self.shapes("land", south, west, north, east)
