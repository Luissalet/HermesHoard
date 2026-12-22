"""The notebook for an agent: read the days, leave something in it, prepare and correct pages, and take the book out."""
from __future__ import annotations

from datetime import datetime

from fastapi import HTTPException

from . import api
from .store import DAY, fail

BOOK = {"type": "string", "description": "Notebook id. Empty: the one that has that day, or the one in use."}
DATE = {"type": "string", "description": "Day, YYYY-MM-DD (what happens before 4:00 belongs to the day before)."}


def _tool(name, en, es, properties, required=(), *, read=False, **hints):
    return {"name": name, "description": f"{en}\n{es}", "inputSchema": {"type": "object", "properties": properties, "required": list(required), "additionalProperties": False},
            "annotations": {"readOnlyHint": read, **({"idempotentHint": True} if read else {}), **hints}}


TOOLS = [
    _tool("notebook_days", "The travel notebooks and the days of one: how many photos, recordings and sentences each has and how its page is.",
          "Los cuadernos de viaje y los días de uno: cuántas fotos, grabaciones y frases tiene cada uno y cómo va su página.", {"notebook": BOOK}, read=True),
    _tool("notebook_day", "One day of the travel notebook: what was left, with its time and place, its bookings and the text of its page.",
          "Un día del cuaderno de viaje: lo que se dejó, con su hora y su lugar, sus reservas y el texto de su página.", {"day": DATE, "notebook": BOOK}, ["day"], read=True),
    _tool("notebook_add", "Leave something in the travel notebook: a sentence, or a photo or recording by its path. Only what the person asks to keep, in their words.",
          "Deja algo en el cuaderno de viaje: una frase, o una foto o grabación por su ruta. Solo lo que la persona pide guardar, con sus palabras.",
          {"text": {"type": "string", "description": "The sentence; with a photo, its caption."}, "path": {"type": "string", "description": "Photo or recording on this computer."},
           "when": {"type": "string", "description": "Local time YYYY-MM-DDTHH:MM. Empty: now, or when the photo was taken."}, "place": {"type": "string"}, "notebook": BOOK}),
    _tool("notebook_set", "Correct something left in the notebook: its text, place or time, whether it goes in the page, or delete it.",
          "Corrige algo del cuaderno: su texto, su lugar o su hora, si va en la página, o lo elimina.",
          {"id": {"type": "string"}, "text": {"type": "string"}, "place": {"type": "string"}, "when": {"type": "string"}, "star": {"type": "boolean", "description": "Always in the page."},
           "aside": {"type": "boolean", "description": "Left out of the page."}, "deleted": {"type": "boolean"}}, ["id"], destructiveHint=False),
    _tool("notebook_page", "Prepare the page of a day or decide about it. do: make, keep, discard, undo, another (arrangement), add (what arrived later), tidy (put their words in order with the model), said or model (which text).",
          "Prepara la página de un día o decide sobre ella. do: make, keep, discard, undo, another (otra composición), add (lo que llegó después), tidy (ordena sus palabras con el modelo), said o model (qué texto).",
          {"day": DATE, "do": {"type": "string", "enum": ["make", "keep", "discard", "undo", "another", "add", "tidy", "said", "model"]}, "notebook": BOOK}, ["day", "do"]),
    _tool("notebook_page_set", "Correct a page: its title, one paragraph (block and text; empty text removes it) or a photo (caption, hero, add, remove). To propose instead of changing, use proposal_open on its uri.",
          "Corrige una página: su título, un párrafo (block y text; sin texto se quita) o una foto (caption, hero, add, remove). Para proponer en vez de cambiar, proposal_open sobre su uri.",
          {"day": DATE, "title": {"type": "string"}, "block": {"type": "string"}, "text": {"type": "string"}, "photo": {"type": "string"}, "caption": {"type": "string"},
           "hero": {"type": "boolean"}, "add": {"type": "boolean"}, "remove": {"type": "boolean"}, "notebook": BOOK}, ["day"]),
    _tool("notebook_export", "The notebook as a book: pdf to read, print for a printer (with its cover), web (a folder that opens in any browser, with the recordings) or markdown. With day, only that page. With trip, the book of that trip, every day of it, though nobody kept a notebook.",
          "El cuaderno como libro: pdf para leer, print para imprenta (con su cubierta), web (una carpeta que se abre en cualquier navegador, con las grabaciones) o markdown. Con day, solo esa página. Con trip, el libro de ese viaje, con todos sus días, aunque nadie llevara cuaderno.",
          {"format": {"type": "string", "enum": ["pdf", "print", "web", "markdown"]}, "day": {"type": "string"}, "trip": {"type": "string", "description": "Id of a trip (trips_list)."}, "notebook": BOOK}, ["format"]),
]
NAMES = {t["name"] for t in TOOLS}


def note(journal, entry):
    out = {k: v for k, v in journal.view(entry).items() if k in ("id", "uri", "kind", "local", "text", "place", "lat", "lon", "seconds", "star", "aside", "name") and v not in (None, "", False)}
    if entry["kind"] == "voice" and entry["heard"].get("state") != "done":
        out["heard"] = entry["heard"].get("state", "waiting")
    return out


def page(journal, book, day):
    view = journal.pages.view(book, day)
    if view is None:
        return None
    doc = view["doc"]
    return {**{k: view[k] for k in ("uri", "state", "edited", "title", "fresh", "versions")}, "text_by": doc["text_by"], "hero": doc["hero"],
            "paragraphs": [{"block": b["id"], "text": b["text"], "from": b.get("from")} for b in doc["blocks"] if b["t"] == "p"],
            "photos": [{"photo": i, "caption": doc["captions"].get(i, "")} for i in photos_of(doc)], "left_out": doc["left"], "open": f"/cuaderno/#/pagina/{day}"}


def photos_of(doc):
    from .page import photos_in
    return photos_in(doc)


def call(journal, name, args):
    args = dict(args or {})
    day, hint, store = str(args.pop("day", "") or ""), str(args.pop("notebook", "") or ""), journal.store
    if name == "notebook_days":
        state = journal.state(hint)
        return {"ok": True, "notebook": state["book"], "notebooks": [{k: b[k] for k in ("id", "uri", "title", "start", "end")} for b in state["books"]], "days": state["days"], "today": state["today"]}
    if name == "notebook_export":
        if args.get("trip"):
            book = journal.books.of_trip(str(args["trip"]))
            return {**journal.books.export(book, str(args.get("format") or "pdf"), day or None), "title": book["title"], "days": len(book["pages"])}
        books = [journal.book_view(b) for b in store.books()]
        found = store.book(hint) if hint else journal.book_of_day(day) if day else journal.current(books)
        if not found:
            fail(404, "no_notebook")
        return journal.books.export(store.book(found["id"]), str(args.get("format") or "pdf"), day or None)
    if name == "notebook_add":
        return add(journal, args, hint)
    if name == "notebook_set":
        body = {k: args[k] for k in ("text", "place", "star", "aside", "deleted") if k in args}
        if args.get("when"):
            body["local"] = args["when"] if len(args["when"]) > 16 else args["when"] + ":00"
        return {"ok": True, "entry": note(journal, api.change(journal, str(args.get("id") or ""), body))}
    if not DAY.match(day):
        fail(422, "invalid_day")
    book = journal.book_of_day(day, hint)
    if book is None:
        fail(404, "no_notebook")
    if name == "notebook_day":
        return {"ok": True, "day": day, "notebook": {"id": book["id"], "title": book["title"]}, "entries": [note(journal, e) for e in store.entries(book["id"], day)],
                "bookings": [{"title": b["title"], "lines": b["lines"], "uri": b["uri"]} for b in journal.trips.bookings(book["trip_id"], day, journal.trips.lang())], "page": page(journal, book, day)}
    if name == "notebook_page":
        api.act(journal, book, day, str(args.get("do") or ""))
    elif name == "notebook_page_set":
        journal.pages.correct(book, day, args)
    return {"ok": True, "day": day, "page": page(journal, book, day)}


def add(journal, args, hint):
    store, now = journal.store, journal.pages.clock()
    when = str(args.get("when") or "")
    try:
        local = datetime.fromisoformat(when[:19]) if when else now.replace(tzinfo=None)
    except ValueError:
        fail(422, "invalid_time")
    text, path = str(args.get("text") or "").strip(), str(args.get("path") or "").strip()
    if not text and not path:
        fail(422, "nothing_to_add")
    body = {"local": local.isoformat(timespec="seconds"), "offset": int(now.utcoffset().total_seconds() // 60), "time_from": "person" if when else "phone", "text": text, "source": "agent", "book": hint}
    if path:
        import mimetypes
        kind = {"image": "photo", "audio": "voice", "video": "video"}.get((mimetypes.guess_type(path)[0] or "").split("/")[0]) or ("photo" if path.lower().endswith((".heic", ".heif")) else "")
        if not kind:
            fail(422, "invalid_kind")
        entry = store.add_file(path, kind=kind, name=path.replace("\\", "/").rsplit("/", 1)[-1], trips=journal.trips.all(), **body)
        if kind == "photo":
            journal.read_photo(entry["id"])
    else:
        from .store import new_id
        entry = store.put_entry(new_id("e"), {"kind": "text", **body}, trips=journal.trips.all(), lang=journal.trips.lang())
    if args.get("place"):
        store.update_entry(entry["id"], person=True, place=str(args["place"])[:120], place_from="person")
    journal.wake()
    return {"ok": True, "entry": note(journal, store.entry(entry["id"]))}


__all__ = ["TOOLS", "NAMES", "call", "HTTPException"]
