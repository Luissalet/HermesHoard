"""Build ``hermes_hoard/journal/atlas/places.xz``: town names and coast, rivers and borders, so that the notebook names places
and draws its maps without asking anyone.

    python scripts/build_notebook_places.py <folder with the downloads>

Downloads: GeoNames (CC BY 4.0) ``cities500.zip``, ``ES.zip``, ``admin1CodesASCII.txt`` as ``admin1.txt``, ``countryInfo.txt`` and, for names in
Spanish, ``alternateNamesV2.zip``; Natural Earth (public domain) 10 m ``land``, ``coastline``, ``lakes``, ``rivers_lake_centerlines``,
``rivers_europe`` and ``admin_0_boundary_lines_land`` as GeoJSON.
"""
import io
import json
import lzma
import sqlite3
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "hermes_hoard" / "journal" / "atlas" / "places.xz"
SKIP = {"PPLX", "PPLH", "PPLQ", "PPLW", "PPLCH", "STLMT"}
TILE, UNIT = 5, 10000


def towns(folder):
    rows = {}
    for name, floor in (("cities500", 0), ("ES", 0)):
        with zipfile.ZipFile(folder / f"{name}.zip") as z, z.open(f"{name}.txt") as raw:
            for line in io.TextIOWrapper(raw, encoding="utf-8"):
                f = line.rstrip("\n").split("\t")
                if f[6] != "P" or f[7] in SKIP:
                    continue
                rows[int(f[0])] = [f[1], f[8], f[10], round(float(f[4]) * UNIT), round(float(f[5]) * UNIT), int(f[14] or 0), int(f[7] in ("PPLC", "PPLA"))]
    return rows


def other_names(folder, wanted):
    """``{id: {"es": …, "en": …}}`` when it differs from the main name."""
    path, best = folder / "alternateNamesV2.zip", {}
    if not path.exists():
        print("sin alternateNamesV2.zip: nombres locales")
        return {}
    with zipfile.ZipFile(path) as z, z.open("alternateNamesV2.txt") as raw:
        for line in io.TextIOWrapper(raw, encoding="utf-8"):
            f = line.rstrip("\n").split("\t")
            if f[2] not in ("es", "en") or len(f) < 8 or f[6] == "1" or f[7] == "1":
                continue
            ident = int(f[1])
            if ident in wanted:
                mark = (f[4] == "1", f[5] != "1", -int(f[0]))
                old = best.setdefault(ident, {}).get(f[2])
                if old is None or mark > old[0]:
                    best[ident][f[2]] = (mark, f[3])
    return {i: {k: v[1] for k, v in names.items()} for i, names in best.items()}


def clip_ring(ring, x0, y0, x1, y1):
    for axis, limit, keep in ((0, x0, 1), (0, x1, -1), (1, y0, 1), (1, y1, -1)):
        out = []
        for i, b in enumerate(ring):
            a = ring[i - 1]
            ina, inb = (a[axis] - limit) * keep >= 0, (b[axis] - limit) * keep >= 0
            if ina != inb:
                t = (limit - a[axis]) / (b[axis] - a[axis])
                out.append((a[0] + t * (b[0] - a[0]), a[1] + t * (b[1] - a[1])))
            if inb:
                out.append(b)
        ring = out
        if len(ring) < 3:
            return []
    return ring


def split_line(line, tile):
    """Pieces of a line by the tile they are in, sharing the point where they meet."""
    out, piece, here = [], [line[0]], None
    for a, b in zip(line, line[1:]):
        cell = (int((a[0] + b[0]) / 2 // tile), int((a[1] + b[1]) / 2 // tile))
        if here is not None and cell != here:
            out.append((here, piece))
            piece = [a]
        here = cell
        piece.append(b)
    out.append((here, piece))
    return out


def simpler(points, tolerance):
    if len(points) < 3:
        return points
    keep, stack = {0, len(points) - 1}, [(0, len(points) - 1)]
    while stack:
        a, b = stack.pop()
        (x0, y0), (x1, y1) = points[a], points[b]
        dx, dy = x1 - x0, y1 - y0
        size, far, at = (dx * dx + dy * dy) or 1e-18, 0.0, -1
        for i in range(a + 1, b):
            x, y = points[i]
            t = max(0.0, min(1.0, ((x - x0) * dx + (y - y0) * dy) / size))
            d = (x - x0 - t * dx) ** 2 + (y - y0 - t * dy) ** 2
            if d > far:
                far, at = d, i
        if far > tolerance * tolerance:
            keep.add(at)
            stack += [(a, at), (at, b)]
    return [points[i] for i in sorted(keep)]


def pack(lines):
    out = bytearray()

    def put(n):
        n = (n << 1) ^ (n >> 63) if n < 0 else n << 1
        while n > 127:
            out.append(n & 127 | 128)
            n >>= 7
        out.append(n)
    for line in lines:
        put(len(line))
        px = py = 0
        for x, y in line:
            qx, qy = round(x * UNIT), round(y * UNIT)
            put(qx - px)
            put(qy - py)
            px, py = qx, qy
    return bytes(out)


def shapes(folder):
    """``{(layer, column, row): [line, …]}``; areas are cut at the edges of the tile, lines at its points."""
    tiles = {}
    add = lambda layer, cell, line: tiles.setdefault((layer, *cell), []).append(line)  # noqa: E731
    for name, layer in (("land", "land"), ("lakes", "lake")):
        for feature in json.loads((folder / f"ne_10m_{name}.geojson").read_text(encoding="utf-8"))["features"]:
            geometry = feature["geometry"]
            for polygon in ([geometry["coordinates"]] if geometry["type"] == "Polygon" else geometry["coordinates"]):
                for ring in polygon:
                    ring = [(p[0], p[1]) for p in ring[:-1]]
                    xs, ys = [p[0] for p in ring], [p[1] for p in ring]
                    for col in range(int(min(xs) // TILE), int(max(xs) // TILE) + 1):
                        strip = clip_ring(ring, col * TILE, -90, (col + 1) * TILE, 90) if max(xs) - min(xs) > TILE else ring
                        if not strip:
                            continue
                        low, high = min(p[1] for p in strip), max(p[1] for p in strip)
                        for row in range(int(low // TILE), int(high // TILE) + 1):
                            cut = clip_ring(strip, col * TILE, row * TILE, (col + 1) * TILE, (row + 1) * TILE)
                            if len(cut) > 2:
                                add(layer, (col, row), cut)
    for name, layer, tolerance in (("coastline", "coast", .0008), ("rivers_lake_centerlines", "river", .002), ("rivers_europe", "river", .002), ("admin_0_boundary_lines_land", "border", .001)):
        for feature in json.loads((folder / f"ne_10m_{name}.geojson").read_text(encoding="utf-8"))["features"]:
            geometry = feature["geometry"]
            if not geometry or "Lake" in str(feature["properties"].get("featurecla")):
                continue
            for line in ([geometry["coordinates"]] if geometry["type"] == "LineString" else geometry["coordinates"]):
                for cell, piece in split_line([(p[0], p[1]) for p in line], TILE):
                    add(layer, cell, simpler(piece, tolerance))
    return tiles


def main(folder):
    folder = Path(folder)
    rows = towns(folder)
    names = other_names(folder, rows)
    used = {(r[1] + "." + r[2]) for r in rows.values()}
    db = sqlite3.connect(":memory:")
    db.executescript("CREATE TABLE towns(cell INTEGER, lat INTEGER, lon INTEGER, name TEXT, es TEXT, en TEXT, country TEXT, region TEXT, pop INTEGER, seat INTEGER);"
                     "CREATE TABLE regions(code TEXT PRIMARY KEY, name TEXT) WITHOUT ROWID; CREATE TABLE countries(code TEXT PRIMARY KEY, name TEXT) WITHOUT ROWID;"
                     "CREATE TABLE shapes(layer TEXT, col INTEGER, row INTEGER, data BLOB, PRIMARY KEY(layer, col, row)) WITHOUT ROWID;")
    data = []
    for ident, (name, country, region, lat, lon, pop, seat) in rows.items():
        more = names.get(ident, {}) if country != "ES" else {}
        es, en = more.get("es", ""), more.get("en", "")
        data.append(((lat // UNIT + 90) * 360 + lon // UNIT + 180, lat, lon, name, "" if es == name else es, "" if en == name else en, country, region, pop, seat))
    db.executemany("INSERT INTO towns VALUES (?,?,?,?,?,?,?,?,?,?)", sorted(data))
    regions = {}
    for line in (folder / "admin1.txt").read_text(encoding="utf-8").splitlines():
        f = line.split("\t")
        if f[0] in used:
            regions[f[0]] = f[1]
    db.executemany("INSERT INTO regions VALUES (?,?)", regions.items())
    db.executemany("INSERT INTO countries VALUES (?,?)", [(f[0], f[4]) for f in (x.split("\t") for x in (folder / "countryInfo.txt").read_text(encoding="utf-8").splitlines()) if len(f) > 4 and len(f[0]) == 2])
    tiles = shapes(folder)
    db.executemany("INSERT INTO shapes VALUES (?,?,?,?)", [(*key, pack(lines)) for key, lines in tiles.items()])
    db.commit()
    db.execute("VACUUM")
    raw = db.serialize()
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_bytes(lzma.compress(raw, preset=9 | lzma.PRESET_EXTREME))
    print(len(rows), "towns,", len(names), "with other names,", len(tiles), "tiles;", len(raw) // 1024, "KB,", OUT.stat().st_size // 1024, "KB packed")


if __name__ == "__main__":
    main(sys.argv[1])
