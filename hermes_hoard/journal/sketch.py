"""The map of a day (or of the whole trip): a drawing in ink with the coast, the rivers and the towns around, the way that was
gone and its stops. SVG, made here; when everything happened within a walk, the walk alone."""
from __future__ import annotations

import math
from html import escape

from .places import km

INK, SOFT, FAINT = "#232321", "#6a675e", "#a39f94"
GROUND, WATER, RIVER = "#e9e5db", "#c9d1d0", "#aebaba"
SANS = "Radio Canada, sans-serif"


class Frame:
    def __init__(self, points, width, height, least_km):
        lats, lons = [p[0] for p in points], [p[1] for p in points]
        self.w, self.h = width, height
        self.lat, self.lon = (min(lats) + max(lats)) / 2, (min(lons) + max(lons)) / 2
        self.shrink = max(.05, math.cos(math.radians(self.lat)))
        tall, wide = (max(lats) - min(lats)) * 111.2, (max(lons) - min(lons)) * 111.2 * self.shrink
        room = .72                                                      # air for the names
        self.km_px = max(tall / (height * room), wide / (width * room), least_km / min(width, height))
        half_lat, half_lon = height * self.km_px / 2 / 111.2, width * self.km_px / 2 / 111.2 / self.shrink
        self.box = (self.lat - half_lat, self.lon - half_lon, self.lat + half_lat, self.lon + half_lon)

    def xy(self, lat, lon):
        return ((lon - self.lon) * 111.2 * self.shrink / self.km_px + self.w / 2, (self.lat - lat) * 111.2 / self.km_px + self.h / 2)


def path(frame, line, close=False):
    out, last = [], None
    for lon, lat in line:
        x, y = frame.xy(lat, lon)
        x, y = max(-4000, min(4000, x)), max(-4000, min(4000, y))
        point = (round(x, 1), round(y, 1))
        if last is None or abs(point[0] - last[0]) + abs(point[1] - last[1]) > .6:
            out.append(f"{point[0]:g} {point[1]:g}")
            last = point
    return "" if len(out) < 2 else "M" + "L".join(out) + ("Z" if close else "")


def stops_of(route, spread):
    """Points one after another; those that would fall on top of each other are one."""
    near, out = max(.12, spread * .035), []
    for p in route:
        same = next((s for s in out[-1:] if km(p["lat"], p["lon"], s["lat"], s["lon"]) < near), None)
        if same is None:
            out.append(dict(p))
        elif not same.get("name") and p.get("name"):
            same["name"] = p["name"]
    return out


def ruler(km_px, width):
    for size in (.1, .2, .5, 1, 2, 5, 10, 20, 50, 100, 200, 500, 1000, 2000):
        if size / km_px >= width * .16:
            return size, size / km_px
    return 5000, 5000 / km_px


def draw(places, route, *, width=440, height=400, lang="es", title="", text=1.22):
    """``route``: ``[{lat, lon, name?, by?}]`` in order; ``by`` is how one got there (flight, train…). ``""`` without points.
    ``text``: how large the names are, for a map that is printed small."""
    route = [p for p in route if p.get("lat") is not None and p.get("lon") is not None]
    if not route:
        return ""
    spread = max(km(a["lat"], a["lon"], b["lat"], b["lon"]) for a in route for b in route)
    # a walk is drawn as a walk when its places have names; otherwise the town where it was says more than a zigzag
    walk = .15 < spread < 6 and len({p["name"] for p in route if p.get("name") and p["name"] != p.get("town")}) > 1
    if spread < 6 and not walk:
        named = next((p for p in route if p.get("name")), route[0])
        route = [{**named, "name": named.get("town") or named.get("name") or ""}]
    stops = stops_of(route, spread)
    frame = Frame([(p["lat"], p["lon"]) for p in stops], width, height, .4 if walk else 95 if len(stops) == 1 else 45)
    out, taken = [], []
    unit = min(width, height) / 440

    def free(box):
        return box[0] >= 4 and box[1] >= 4 and box[2] <= width - 4 and box[3] <= height - 4 and all(box[2] < t[0] or box[0] > t[2] or box[3] < t[1] or box[1] > t[3] for t in taken)

    def label(x, y, said, size, colour, weight=400, gap=9, force=False):
        size *= text
        wide = len(said) * size * .54
        spots = ((gap, size * .35, "start"), (-gap, size * .35, "end"), (0, -gap - 2, "middle"), (0, gap + size * .9, "middle"))
        for dx, dy, anchor in spots:
            left = x + dx - (0 if anchor == "start" else wide if anchor == "end" else wide / 2)
            box = (left - 2, y + dy - size * .85, left + wide + 2, y + dy + size * .3)
            if free(box):
                break
        else:
            if not force:
                return False
            dx, dy, anchor = spots[0] if x < width * .6 else spots[1]
            left = x + dx - (0 if anchor == "start" else wide)
            box = (left - 2, y + dy - size * .85, left + wide + 2, y + dy + size * .3)
        taken.append(box)
        out.append(f'<text x="{x + dx:.1f}" y="{y + dy:.1f}" text-anchor="{anchor}" font-family="{SANS}" font-size="{size:.1f}" font-weight="{weight}" '
                   f'fill="{colour}" stroke="{GROUND}" stroke-width="{3 * unit:.1f}" stroke-linejoin="round" paint-order="stroke">{escape(said)}</text>')
        return True

    base = []
    if not walk:
        box = frame.box
        land = [path(frame, ring, True) for ring in places.shapes("land", *box)]
        coast = [path(frame, line) for line in places.shapes("coast", *box)]
        base.append(f'<rect width="{width}" height="{height}" fill="{WATER if land or coast else GROUND}"/>')
        if land:
            base.append(f'<path d="{"".join(land)}" fill="{GROUND}" shape-rendering="crispEdges" fill-rule="evenodd"/>')
        lakes = "".join(path(frame, ring, True) for ring in places.shapes("lake", *box))
        if lakes:
            base.append(f'<path d="{lakes}" fill="{WATER}"/>')
        rivers = "".join(path(frame, line) for line in places.shapes("river", *box))
        if rivers and frame.km_px < 2.2:
            base.append(f'<path d="{rivers}" fill="none" stroke="{RIVER}" stroke-width="{1.7 * unit:.1f}" stroke-linejoin="round"/>')
        shore = "".join(coast)
        if shore:
            base.append(f'<path d="{shore}" fill="none" stroke="{SOFT}" stroke-width="{1 * unit:.1f}" stroke-linejoin="round"/>')
        borders = "".join(path(frame, line) for line in places.shapes("border", *box))
        if borders:
            base.append(f'<path d="{borders}" fill="none" stroke="{FAINT}" stroke-width="{1.3 * unit:.1f}" stroke-dasharray="{6 * unit:.1f} {4 * unit:.1f}"/>')
    else:
        base.append(f'<rect width="{width}" height="{height}" fill="{GROUND}"/>')

    way = []
    for a, b in zip(stops, stops[1:]):
        (x1, y1), (x2, y2) = frame.xy(a["lat"], a["lon"]), frame.xy(b["lat"], b["lon"])
        size = math.hypot(x2 - x1, y2 - y1)
        bend = .16 if b.get("by") in ("flight", "ferry") else .05
        cx, cy = (x1 + x2) / 2 + (y2 - y1) * bend, (y1 + y2) / 2 - (x2 - x1) * bend
        dash = f' stroke-dasharray="{7 * unit:.1f} {5 * unit:.1f}"' if b.get("by") in ("flight", "ferry") else ""
        for n in range(1, int(size // (12 * unit))):                    # the names keep off the way
            t = n * 12 * unit / size
            px, py = (1 - t) ** 2 * x1 + 2 * t * (1 - t) * cx + t * t * x2, (1 - t) ** 2 * y1 + 2 * t * (1 - t) * cy + t * t * y2
            taken.append((px - 2, py - 2, px + 2, py + 2))
        if size > 1:
            way.append(f'<path d="M{x1:.1f} {y1:.1f}Q{cx:.1f} {cy:.1f} {x2:.1f} {y2:.1f}" fill="none" stroke="{INK}" stroke-width="{2.4 * unit:.1f}" stroke-linecap="round"{dash}/>')
    for i, p in enumerate(stops):
        x, y = frame.xy(p["lat"], p["lon"])
        big = 6.2 if i in (0, len(stops) - 1) else 4.6
        taken.append((x - 7, y - 7, x + 7, y + 7))
        way.append(f'<circle cx="{x:.1f}" cy="{y:.1f}" r="{big * unit:.1f}" fill="{INK if i or len(stops) == 1 else GROUND}" stroke="{INK}" stroke-width="{2.2 * unit:.1f}"/>')
    # the scale first: it has to be there; then the stops, then the towns around if they fit
    size, long = ruler(frame.km_px, width)
    said = (f"{size:g} km" if size >= 1 else f"{size * 1000:g} m").replace(".", "." if lang == "en" else ",")
    x0, y0 = 14 * unit, height - 14 * unit
    taken.append((x0 - 4, y0 - 26 * unit, x0 + max(long, 60 * unit) + 4, height))
    seen = set()
    for i in sorted(range(len(stops)), key=lambda i: (i not in (0, len(stops) - 1), i)):
        p = stops[i]
        if p.get("name") and p["name"] not in seen:
            seen.add(p["name"])
            label(*frame.xy(p["lat"], p["lon"]), p["name"], 17 * unit, INK, 600, gap=12 * unit, force=len(seen) <= 2)
    if not walk:
        around = 0
        for lat, lon, names, pop in places.towns(*frame.box, limit=80, least=0 if frame.km_px < .6 else int(min(300000, 60 * frame.km_px * 440))):
            name = places.said(names, lang)
            if name in seen or around >= 9:
                continue
            x, y = frame.xy(lat, lon)
            if not (12 < x < width - 12 and 12 < y < height - 12) or any(t[0] - 2 < x < t[2] + 2 and t[1] - 2 < y < t[3] + 2 for t in taken):
                continue
            if label(x, y, name, 12.5 * unit, SOFT, gap=7 * unit):
                out.append(f'<circle cx="{x:.1f}" cy="{y:.1f}" r="{2 * unit:.1f}" fill="{SOFT}"/>')
                taken.append((x - 4, y - 4, x + 4, y + 4))
                around += 1
    scale = (f'<path d="M{x0:.1f} {y0 - 5 * unit:.1f}V{y0:.1f}H{x0 + long:.1f}V{y0 - 5 * unit:.1f}" fill="none" stroke="{SOFT}" stroke-width="{1.4 * unit:.1f}"/>'
             f'<text x="{x0:.1f}" y="{y0 - 9 * unit:.1f}" font-family="{SANS}" font-size="{11.5 * unit * text:.1f}" fill="{SOFT}">{said}</text>')
    name = escape(title or ("Map of the day" if lang == "en" else "Mapa del día"), quote=True)
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {width} {height}" width="{width}" height="{height}" role="img" aria-label="{name}">'
            f'<defs><clipPath id="m"><rect width="{width}" height="{height}"/></clipPath></defs><g clip-path="url(#m)">{"".join(base)}{"".join(way)}{"".join(out)}{scale}</g></svg>')
