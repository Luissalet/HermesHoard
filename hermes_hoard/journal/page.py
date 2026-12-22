"""The page of a day: which photos, in what order, beside which words, and what is known of where one was.

:func:`compose` is a calculation over what is there: the same things give the same page, and nothing in it comes from
anywhere else. What the person corrects by hand is theirs; rebuilding never writes over it.
"""
from __future__ import annotations

import hashlib
import json

from . import media, words
from .places import km

NEAR_MIN = 40                       # how close in time a photo without a place is to one that has it
WEEK = {"es": "lunes martes miércoles jueves viernes sábado domingo".split(), "en": "Monday Tuesday Wednesday Thursday Friday Saturday Sunday".split()}


def fingerprint(entries, bookings):
    """Changes when something the page is made of changes; not when a photo's heavy original replaces its light copy."""
    rows = [[e["id"], e["kind"], e["text"], e["local"], e["place"], round(e["lat"] or 0, 3), round(e["lon"] or 0, 3), e["star"], e["aside"], bool(e["sha256"]) or e["kind"] == "text"] for e in entries]
    return hashlib.sha1(json.dumps([rows, [[b["title"], b["lines"]] for b in bookings]], ensure_ascii=False).encode()).hexdigest()[:16]


# ---------------------------------------------------------------------------------------------------- photos
def usable(e):
    return e["kind"] == "photo" and not e["aside"] and e["media"] in ("ready", "reduced") and "unreadable" not in (e["look"] or {"unreadable": 1})


def shape(e):
    return (e["width"] or 4) / (e["height"] or 3)


def choose(entries, said=0):
    """``(chosen, left)``: the best photos of the day in their order, and why the others stay out."""
    photos = [e for e in entries if usable(e)]
    left = [{"id": e["id"], "why": "aside" if e["aside"] else "unreadable"} for e in entries if e["kind"] == "photo" and not usable(e) and e["look"]]
    groups = []
    for e in photos:
        same = next((g for g in groups if any(e["sha256"] == o["sha256"] or (d := media.distance(e["look"], o["look"])) < .075 or d < .2 and words.minutes(e["local"], o["local"]) < 12 for o in g)), None)
        if same is None:
            groups.append([e])
        else:
            same.append(e)
    ranked = lambda e: (e["star"], bool(e["text"]), media.quality(e["look"]))  # noqa: E731
    best = []
    for group in groups:
        top = max(group, key=ranked)
        best += [e for e in group if e is top or e["star"]]
        left += [{"id": e["id"], "why": "same", "as": top["id"]} for e in group if e is not top and not e["star"]]
    if len(best) > 3:
        sharp = sorted(e["look"].get("sharp", 0) for e in best)
        middle = sharp[len(sharp) // 2]
        blurred = [e for e in best if not e["star"] and not e["text"] and (e["look"].get("sharp", 0) < max(14, middle * .03) or media.quality(e["look"]) < .2)]
        if len(best) - len(blurred) >= 3:
            best = [e for e in best if e not in blurred]
            left += [{"id": e["id"], "why": "blurred"} for e in blurred]
    limit = max(5, min(10, 5 + said // 350 + sum(e["star"] for e in best)))
    if len(best) > limit:
        first, last = best[0]["ts"], best[-1]["ts"]
        chosen = [e for e in best if e["star"]][:limit + 4]
        rest = [e for e in best if e not in chosen]
        while rest and len(chosen) < limit:
            def value(e):
                far = min((media.distance(e["look"], c["look"]) for c in chosen), default=.6)
                apart = min((abs(e["ts"] - c["ts"]) for c in chosen), default=0) / max(1.0, last - first)
                return media.quality(e["look"]) + .9 * far + .7 * min(.4, apart) + (.35 if e["text"] else 0)
            pick = max(rest, key=value)
            chosen.append(pick)
            rest.remove(pick)
        left += [{"id": e["id"], "why": "enough"} for e in rest]
        best = chosen
    return sorted(best, key=lambda e: (e["ts"], e["id"])), left


def rows_of(photos, wanted=2.35, most=3):
    """Photos in rows of the same height that fill the width without cutting any: the split with the evenest rows."""
    n = len(photos)
    if not n:
        return []
    cost, cut = [0.0] + [9e9] * n, [0] * (n + 1)
    for end in range(1, n + 1):
        for start in range(max(0, end - most), end):
            wide = sum(max(.5, min(2.4, shape(p))) for p in photos[start:end])
            price = cost[start] + (wide - wanted) ** 2 + (.5 if end - start == 1 and wide < 1 else 0)
            if price < cost[end]:
                cost[end], cut[end] = price, start
    out, end = [], n
    while end:
        out.append([p["id"] for p in photos[cut[end]:end]])
        end = cut[end]
    return out[::-1]


# ---------------------------------------------------------------------------------------------------- where
def whereabouts(entries, places, lang):
    """``{entry id: name}`` for what has a place, and the ordered points of the day. A name the person wrote always wins."""
    names, points = {}, []
    for e in entries:
        if e["lat"] is None or e["aside"]:
            if e["place"]:
                names[e["id"]] = e["place"]
            continue
        found = places.at(e["lat"], e["lon"], lang)
        town = found["name"] if found and found["exact"] else ""
        names[e["id"]] = e["place"] or town
        points.append({"lat": e["lat"], "lon": e["lon"], "at": e["local"], "name": e["place"] or town, "town": town, "entry": e["id"]})
    known = [e for e in entries if names.get(e["id"])]
    for e in entries:
        if e["id"] not in names and known:
            near = min(known, key=lambda k: words.minutes(e["local"], k["local"]))
            if words.minutes(e["local"], near["local"]) <= NEAR_MIN:
                names[e["id"]] = names[near["id"]]
    return names, points


def route(points, bookings, places, day):
    """Where one was, in order: the stations of the day's journeys and the places of what was left. Nothing is filled in between."""
    out = [dict(p) for p in points]
    for b in bookings:
        journey = b["kind"] in ("flight", "train", "bus", "ferry")
        ends = b.get("places") or []
        if not journey:
            continue
        if len(ends) != 2 or b["at"][:10] != day:
            continue
        # an airport is that of the city everyone means by the name, however near a village called the same is
        cities = [places.find(p["city"] or p["name"], p.get("country") or "") for p in ends] if all(p.get("code") for p in ends) else []
        found = cities if cities and all(cities) else places.journey(*[(p["city"] or p["name"], p.get("country") or "") for p in ends], near=[(p["lat"], p["lon"]) for p in points])
        if not found:
            continue
        start = b["at"]
        out.append({**found[0], "at": start, "journey": b["id"]})
        arrives = (b.get("arrives") or start)
        out.append({**found[1], "at": max(arrives, start), "by": b["kind"], "journey": b["id"]})
    return sorted(out, key=lambda p: (p["at"], p.get("by") or ""))


def title_of(points, bookings, names, entries, day, lang):
    """The towns of the day, by how much was left in each. Without any, the day of the week: a title is not made up."""
    from datetime import date
    count = {}
    for p in points:
        if p["town"]:
            count[p["town"]] = count.get(p["town"], 0) + 1
    if not count:
        for e in entries:
            if e["place"]:
                count[e["place"]] = count.get(e["place"], 0) + 1
    order = {t: i for i, t in enumerate(count)}
    towns = sorted(sorted(count, key=lambda t: -count[t])[:3], key=lambda t: order[t])
    if not towns:
        for b in bookings:
            ends = [p.get("city") or p.get("name") for p in b.get("places") or []]
            towns += [t for t in ends[-1:] if t and t not in towns]
        towns = towns[:2]
    if len(towns) == 1:
        return towns[0]
    if len(towns) > 1:
        last = towns[-1]
        joint = " and " if lang == "en" else " e " if words.plain(last)[:1] == "i" or words.plain(last)[:2] == "hi" and words.plain(last)[:3] not in ("hie", "hia") else " y "
        return ", ".join(towns[:-1]) + joint + last
    return WEEK["en" if lang == "en" else "es"][date.fromisoformat(day).weekday()].capitalize()


# ---------------------------------------------------------------------------------------------------- the page
def compose(entries, bookings, places, day, *, lang="es", written=None, turn=0, before=None):
    """The page as data. ``written``: paragraphs already tidied; ``turn``: another arrangement of the same things."""
    rows = words.said(entries)
    text = written if written is not None else words.paragraphs(rows)
    chosen, left = choose(entries, sum(len(r["text"]) for r in rows))
    names, points = whereabouts(entries, places, lang)
    hero = opening(chosen, turn, before)
    rest = [e for e in chosen if e is not hero]
    blocks = [{"id": f"p{i + 1}", "t": "p", "text": p["text"], "from": p["from"], "at": p["at"]} for i, p in enumerate(text)]
    # photos left together stay together, after the words of that moment
    batches = []
    for e in rest:
        if batches and words.minutes(batches[-1][-1]["local"], e["local"]) < 75 and len(batches[-1]) < 4:
            batches[-1].append(e)
        else:
            batches.append([e])
    if len(batches) > max(2, len(blocks)):                               # more moments than words: gather them
        flat, size = [e for b in batches for e in b], max(3, -(-len(rest) // max(1, min(3, len(blocks) or 1))))
        batches = [flat[i:i + size] for i in range(0, len(flat), size)]
    out = list(blocks)
    for number, batch in enumerate(batches):
        big = next((e for e in batch if e["star"] and shape(e) < .9 and len(rest) > 2), None) if turn % 2 == 0 else None
        if big and len(batch) > 1:
            batch = [e for e in batch if e is not big]
        elif big:
            batch = []
        made = [{"id": f"f{number + 1}", "t": "photos", "rows": rows_of(batch, 2.35 if (turn + number) % 2 == 0 else 1.7)}] if batch else []
        if big:
            made.append({"id": f"g{number + 1}", "t": "photo", "photo": big["id"]})
        moment = (batch or [big])[0]["local"]
        at = max((i for i, b in enumerate(out) if b["t"] == "p" and b["at"] <= moment), default=0 if blocks else -1)
        while at + 1 < len(out) and out[at + 1]["t"] != "p":
            at += 1
        out[at + 1:at + 1] = made
    return {"v": 1, "day": day, "lang": lang, "title": title_of(points, bookings, names, entries, day, lang), "hero": hero["id"] if hero else "", "blocks": out,
            "captions": {e["id"]: words.clean(e["text"]).rstrip(".") for e in chosen if e["text"]},
            "bookings": [{"id": b["id"], "kind": b["kind"], "title": b["title"], "lines": b["lines"]} for b in bookings],
            "route": route(points, bookings, places, day), "names": {k: v for k, v in names.items() if v}, "voices": [e["id"] for e in entries if e["kind"] == "voice" and not e["aside"]],
            "left": left, "turn": turn, "text_by": "person" if written is None else "model"}


def opening(chosen, turn, before):
    """The photo that opens the page: the one marked, else the best that does not repeat yesterday's shape."""
    if not chosen:
        return None
    marked = [e for e in chosen if e["star"]]
    pool = marked or chosen
    tall_before = before is not None and before < 1
    value = lambda e: media.quality(e["look"]) + (.12 if shape(e) >= 1.2 else 0) - (.2 if before is not None and (shape(e) < 1) == tall_before else 0)  # noqa: E731
    order = sorted(pool, key=lambda e: -value(e))
    if turn and len(chosen) > 1 and not marked:
        order = sorted(chosen, key=lambda e: -value(e))
    return order[turn % len(order)]


def photos_in(doc):
    out = [doc["hero"]] if doc.get("hero") else []
    for b in doc.get("blocks") or []:
        out += [i for row in b["rows"] for i in row] if b["t"] == "photos" else [b["photo"]] if b["t"] == "photo" else []
    return out


def length(points):
    """Kilometres in a straight line between the points of a day."""
    return sum(km(a["lat"], a["lon"], b["lat"], b["lon"]) for a, b in zip(points, points[1:]))
