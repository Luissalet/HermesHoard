"""A day and the whole notebook as HTML: the same drawing for the phone, for the copy that is kept and for a preview."""
from __future__ import annotations

import re
from datetime import date
from html import escape

from . import sketch
from .page import WEEK, shape
from .store import MONTHS

ICONS = {"flight": "M4 19.500h16M5 13l2.200.6 3-2.400-4.400-4.600 1.900-.5 6 3 3.600-2.800c1-.7 2.400-.3 2.600.4.2.8-.4 1.500-1.400 2L7.300 16z", "train": "M7 4h10v12H7zM7 10h10M9 16l-2 4M15 16l2 4",
         "bus": "M5 5h14v11H5zM5 11h14M8 16v3M16 16v3", "ferry": "M4 14h16l-2 5H6zM7 14V8h10v6M12 4v4", "car": "M4 16v-4l2-5h12l2 5v4zM4 12h16M7 16v2M17 16v2",
         "lodging": "M4 6v13M4 15h16v4M20 15v-3a3 3 0 0 0-3-3H9v6", "event": "M5 6h14v4a2 2 0 0 0 0 4v4H5v-4a2 2 0 0 0 0-4z"}


def long_day(day, lang, year=False):
    d = date.fromisoformat(day)
    week, month = WEEK["en" if lang == "en" else "es"][d.weekday()], MONTHS["en" if lang == "en" else "es"][d.month - 1]
    return f"{week} {d.day} {month}{f' {d.year}' if year else ''}" if lang == "en" else f"{week} {d.day} de {month}{f' de {d.year}' if year else ''}"


def typeset(text):
    """Quotes, dashes and spaces as printed; the words stay as they were said."""
    text = escape(text, quote=False)
    text = re.sub(r'(^|[\s(¿¡—])"(?=\S)', r"\1«", text).replace('"', "»")
    text = text.replace("...", "…").replace(" - ", " – ")
    return re.sub(r"(\d) (?=(?:km|m|h|kg|€|euros|grados)\b)", "\\1\u00a0", text)


def photo(entry, source, doc, *, big=False):
    ratio = max(.4, min(2.6, shape(entry)))
    caption = (doc.get("captions") or {}).get(entry["id"], "")
    alt = caption or (doc.get("names") or {}).get(entry["id"], "") or entry["local"][11:16]
    figure = (f'<figure class="pg-f{" pg-grande" if big else ""}{" pg-alto" if ratio < 1 else ""}" style="--r:{ratio:.4f}" data-f="{entry["id"]}">'
              f'<img src="{escape(source(entry, 1280), quote=True)}" alt="{escape(alt, quote=True)}" loading="lazy" decoding="async">')
    return figure + (f'<figcaption>{typeset(caption)}</figcaption>' if caption else "") + "</figure>"


def day_html(doc, entries, source, places, *, level=2, voice=None):
    """``source(entry, width)`` says where a photo is served from and ``voice(entry)`` a recording, to hear a paragraph as it was
    said. Every part keeps the id it has in the page (``data-b``)."""
    by_id, lang = {e["id"]: e for e in entries}, doc.get("lang") or "es"

    def hear(block):
        if voice is None:
            return ""
        found = next((e for i in block.get("from") or [] if (e := by_id.get(i)) and e["kind"] == "voice" and e["sha256"]), None)
        url = voice(found) if found else ""
        return f'<button type="button" class="pg-oir" data-a="{escape(url, quote=True)}" aria-pressed="false" aria-label="{"Hear it" if lang == "en" else "Oírlo"}"><svg viewBox="0 0 24 24" aria-hidden="true"><path d="M8 5.500v13l10.500-6.500z"/></svg></button>' if url else ""
    hero, out = by_id.get(doc.get("hero")), []
    tall = hero is not None and shape(hero) < 1
    if hero is not None:
        out.append(f'<div class="pg-abre">{photo(hero, source, doc, big=True)}</div>')
    out.append(f'<header class="pg-cab"><p>{long_day(doc["day"], lang)}</p><h{level} data-b="title">{typeset(doc.get("title") or "")}</h{level}></header>')
    side = []
    if doc.get("bookings"):
        side.append('<ul class="pg-datos">' + "".join(
            f'<li><svg viewBox="0 0 24 24" aria-hidden="true"><path d="{ICONS.get(b["kind"], ICONS["event"])}"/></svg><b>{escape(b["title"])}</b>' + "".join(f"<span>{escape(x)}</span>" for x in b["lines"]) + "</li>" for b in doc["bookings"]) + "</ul>")
    drawn = sketch.draw(places, doc.get("route") or [], lang=lang)
    if drawn:
        side.append(f'<div class="pg-mapa">{drawn}</div>')
    if side:
        out.append(f'<aside class="pg-lado">{"".join(side)}</aside>')
    body = []
    for b in doc.get("blocks") or []:
        if b["t"] == "p":
            body.append(f'<p data-b="{b["id"]}">{typeset(b["text"])}{hear(b)}</p>')
        elif b["t"] == "photos":
            rows = "".join('<div class="pg-fila">' + "".join(photo(by_id[i], source, doc) for i in row if i in by_id) + "</div>" for row in b["rows"] if any(i in by_id for i in row))
            body.append(f'<div class="pg-fotos" data-b="{b["id"]}">{rows}</div>' if rows else "")
        elif b["t"] == "photo" and b["photo"] in by_id:
            body.append(f'<div class="pg-sola" data-b="{b["id"]}">{photo(by_id[b["photo"]], source, doc, big=True)}</div>')
    out.append(f'<div class="pg-texto">{"".join(body)}</div>')
    kind = "alta" if tall else "ancha" if hero is not None else "sin"
    return f'<article class="pg pg-{kind}{"" if side else " pg-sola-col"}" id="d{doc["day"]}" data-day="{doc["day"]}" lang="{lang}" data-look="content">{"".join(out)}</article>'
