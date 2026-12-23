"""An agent's changes to a trip or a shipment, kept apart until the person keeps or discards them one by one.

The engine is the family's (``hoard_link.fam_proposals``, contract in the Hub's ``docs/commons/proposals.md``); here are the
two things that can be proposed on, read as plain documents, and how each place of them is written with the app's own
functions.
"""

from __future__ import annotations

import json
from typing import Any, Callable
from uuid import uuid4

from .errors import PhileasError
from .hoard_link import fam_proposals
from .hoard_link.fam_proposals import MISSING
from .travel import notices
from .travel.ops import SEGMENT_INPUT
from .travel.model import KIND_LABELS
from .travel.preparations import items_for

TRIP_FIELDS = ("title", "notes", "currency", "muted", "cancelled")
SHIPMENT_FIELDS = ("label", "item", "merchant", "carrier", "tracking_number", "origin_country", "notes", "muted", "archived")
SEGMENT_FIELDS = tuple(k for k in SEGMENT_INPUT if k != "kind")

LABELS = {
    "es": {"title": "Nombre", "notes": "Notas", "currency": "Moneda", "muted": "Sin avisos", "cancelled": "Cancelado", "label": "Nombre",
           "item": "Artículo", "merchant": "Tienda", "carrier": "Transportista", "tracking_number": "Número de seguimiento",
           "origin_country": "País de origen", "archived": "Archivado", "number": "Número", "booking_ref": "Localizador", "provider": "Empresa",
           "from_code": "Salida", "from_name": "Salida", "to_code": "Llegada", "to_name": "Llegada", "dep_local": "Hora de salida",
           "arr_local": "Hora de llegada", "terminal": "Terminal", "gate": "Puerta", "seat": "Asiento", "coach": "Coche",
           "travel_class": "Clase", "passengers": "Pasajeros", "price": "Precio", "address": "Dirección", "status": "Estado",
           "due": "Fecha", "done": "Hecho", "preparation": "Preparativo", "segment": "Reserva"},
    "en": {"title": "Name", "notes": "Notes", "currency": "Currency", "muted": "Muted", "cancelled": "Cancelled", "label": "Name",
           "item": "Item", "merchant": "Shop", "carrier": "Carrier", "tracking_number": "Tracking number", "origin_country": "Origin country",
           "archived": "Archived", "number": "Number", "booking_ref": "Booking reference", "provider": "Company", "from_code": "From",
           "from_name": "From", "to_code": "To", "to_name": "To", "dep_local": "Departure time", "arr_local": "Arrival time",
           "terminal": "Terminal", "gate": "Gate", "seat": "Seat", "coach": "Coach", "travel_class": "Class", "passengers": "Passengers",
           "price": "Price", "address": "Address", "status": "Status", "due": "Date", "done": "Done", "preparation": "Preparation", "segment": "Booking"},
}

# These only touch the app's database, so they run for real inside a transaction that is always undone.
REHEARSE = frozenset({"trip_get", "segment_get", "shipment_get", "trip_update", "segment_add", "segment_update", "segment_delete",
                      "checkin_done", "shipment_update"})
COVERS = ("trips", "segments", "shipments", "deleted_segments")


# ---------------------------------------------------------------------------------------------------- the documents
def load_trip(svc: Any, ident: str) -> Any:
    try:
        trip = svc.tstore.trip(ident)
    except PhileasError:
        return None
    segments = sorted(svc.tstore.segments(trip_id=ident), key=lambda s: s["id"])
    return {**{k: trip.get(k) for k in TRIP_FIELDS},
            "preparations": [{"id": t["id"], "title": t["title"], "due": t.get("due") or "", "done": bool(t["done"])} for t in items_for(trip)],
            "segments": [{"id": s["id"], "kind": s["kind"], **{k: s.get(k) for k in SEGMENT_FIELDS}, "checkin_done": bool(s.get("checkin_done"))}
                         for s in segments]}


def write_preparations(svc: Any, ident: str, tasks: list[dict[str, Any]]) -> None:
    svc.tstore.db.execute("UPDATE trips SET extra = json_set(extra, '$.preparations', json(?)), updated_ts = ? WHERE id = ?",
                          (json.dumps(tasks, ensure_ascii=False), svc.clock(), ident))


#: what an undo took away in this run, row by row: a thing that is put back gets also what its document does not say
_AWAY: dict[str, dict[str, Any]] = {}


def _pasted(svc: Any, table: str, field: str, ident: str) -> list[str]:
    """The mails pasted by hand that this thing came from."""
    rows = svc.tstore.db.query(f"SELECT DISTINCT message_id FROM {table} WHERE {field} = ? AND message_id LIKE '<pasted-%'", (ident,))
    return [r["message_id"] for r in rows]


def _unread(svc: Any, mails: list[str], rows: list[dict[str, Any]] = ()) -> None:
    """Forget pasted mails that nothing came out of any more, so that they can be pasted again. ``rows``: the bookings they brought."""
    for row in rows if mails else ():
        svc.tstore.unforget(row)
    for mail in mails:
        svc.tstore.db.execute("DELETE FROM mails WHERE message_id = ? AND NOT EXISTS (SELECT 1 FROM segment_mails s WHERE s.message_id = mails.message_id)", (mail,))


def _whole_trip(svc: Any, ident: str, value: Any) -> None:
    db = svc.tstore.db
    if value is MISSING:
        segments = svc.tstore.segments(trip_id=ident, include_cancelled=True)
        mails = [m for s in segments for m in _pasted(svc, "segment_mails", "segment_id", s["id"])]
        _AWAY[ident] = {"trip": svc.tstore.trip(ident), "segments": segments}
        svc.travel.delete_trip(ident)
        _unread(svc, mails, segments)
        return
    kept = _AWAY.pop(ident, {"trip": {}, "segments": []})
    row = {"pinned": True, "extra": {"manual": True, "title_manual": True}, **kept["trip"], **{k: value.get(k) for k in TRIP_FIELDS if value.get(k) is not None}}
    svc.tstore.create_trip(**{**row, "id": ident})
    rows = {s["id"]: s for s in kept["segments"]}
    for seg in value.get("segments") or []:
        if seg["id"] in rows:
            svc.tstore.create_segment(**{**rows[seg["id"]], "trip_id": ident})
            svc.tstore.unforget(rows[seg["id"]])
        else:
            made = svc.travel.add_segment(trip=ident, **{k: v for k, v in seg.items() if k in SEGMENT_INPUT and v not in (None, "", [])})["segment"]["id"]
            db.execute("UPDATE segments SET id = ? WHERE id = ?", (seg["id"], made))
    if value.get("preparations"):
        write_preparations(svc, ident, [{k: v for k, v in t.items() if k != "due" or v} for t in value["preparations"]])
    svc.travel.regroup(quiet=True)


def _known(svc: Any, field: str, fields: tuple[str, ...]) -> None:
    """A field the app does not write must fail: kept in silence, the person would believe it is there."""
    if field in fields:
        return
    dates = field in ("start_date", "end_date")
    if _lang(svc) == "en":
        raise PhileasError("invalid", "The dates of a trip come from its bookings; change those." if dates else f"Hermes does not keep «{field}» here, so nothing was written.",
                           "It has: " + ", ".join(fields) + ".")
    raise PhileasError("invalid", "Las fechas de un viaje salen de sus reservas; cambia la reserva." if dates else f"Hermes no guarda «{field}» aquí, así que no se ha escrito nada.",
                       "Tiene: " + ", ".join(fields) + ".")


def apply_trip(svc: Any, ref: fam_proposals.Ref, value: Any) -> Any:
    parts = ref.parts
    if not parts:
        return _whole_trip(svc, ref.id, value)
    if len(parts) == 1:
        _known(svc, parts[0], TRIP_FIELDS)
        svc.travel.update_trip(ref.id, **{parts[0]: value})
        return None
    place, ident = parts[0], parts[1]
    if place == "preparations":
        tasks = [dict(t) for t in items_for(svc.tstore.trip(ref.id))]
        if len(parts) == 2 and value is not MISSING:
            tasks = [t for t in tasks if t["id"] != ident]
            entry = {"id": ident, "title": value["title"], "done": bool(value.get("done")), **({"due": value["due"]} if value.get("due") else {})}
            at = next((i + 1 for i, t in enumerate(tasks) if t["id"] == ref.after), 0 if ref.after is None else len(tasks))
            tasks.insert(at, entry)
        elif len(parts) == 2:
            tasks = [t for t in tasks if t["id"] != ident]
        else:
            task = next((t for t in tasks if t["id"] == ident), None)
            if task is None:
                raise PhileasError("not_found", "That preparation is not in the trip any more.")
            if parts[2] == "@after":
                tasks.remove(task)
                tasks.insert(next((i + 1 for i, t in enumerate(tasks) if t["id"] == value), 0), task)
            else:
                task[parts[2]] = value
        write_preparations(svc, ref.id, tasks)
        return None
    if place == "segments":
        if len(parts) == 2 and value is MISSING:
            row, mails = svc.tstore.segment(ident), _pasted(svc, "segment_mails", "segment_id", ident)
            svc.travel.delete_segment(ident)
            _unread(svc, mails, [row])
            return None
        if len(parts) == 2:
            fields = {k: v for k, v in value.items() if k in SEGMENT_INPUT and v not in (None, "", [])}
            return "segments/" + svc.travel.add_segment(trip=ref.id, **fields)["segment"]["id"]
        if parts[2] == "checkin_done":
            svc.travel.set_checkin_done(ident, bool(value))
        elif parts[2] != "@after":
            _known(svc, parts[2], SEGMENT_FIELDS)
            svc.travel.update_segment(ident, **{parts[2]: "" if value is None else value})
        return None
    raise PhileasError("invalid", f"A trip has no {ref.path}.")


def load_shipment(svc: Any, ident: str) -> Any:
    try:
        row = svc.store.shipment(ident)
    except PhileasError:
        return None
    return {k: row.get(k) for k in SHIPMENT_FIELDS}


def apply_shipment(svc: Any, ref: fam_proposals.Ref, value: Any) -> None:
    if ref.parts:
        _known(svc, ref.parts[0], SHIPMENT_FIELDS)
        svc.edit(ref.id, {ref.parts[0]: value})
    elif value is MISSING:
        mails = [*_pasted(svc, "shipment_mails", "shipment_id", ref.id), *_pasted(svc, "mails", "shipment_id", ref.id)]
        _AWAY[ref.id] = svc.store.shipment(ref.id)
        svc.store.delete_shipment(ref.id)
        _unread(svc, mails)
    else:
        svc.store.create_shipment(**{**_AWAY.pop(ref.id, {}), **{k: v for k, v in value.items() if v is not None}, "id": ref.id})


def _made(read: Callable[[Any, str], dict[str, Any]]) -> Callable[[Any, str], Any]:
    def when(svc: Any, ident: str) -> Any:
        try:
            return read(svc, ident)["created_ts"]
        except PhileasError:
            return None
    return when


def _answered(name: str, result: Any) -> tuple[list[Any], list[Any]]:
    """The trips and the shipments in the answer of a tool that may have made them."""
    one = lambda key: (result.get(key) or {}).get("id") if isinstance(result.get(key), dict) else None  # noqa: E731
    if not isinstance(result, dict):
        return [], []
    if name in ("trip_paste", "mail_paste"):
        return list(result.get("trips") or []), [s.get("id") for s in result.get("shipments") or [] if isinstance(s, dict)]
    return [one("trip")] if name in ("trip_create", "segment_add") else [], [one("shipment")] if name == "shipment_add" else []


def _lang(svc: Any) -> str:
    return "en" if svc.setting("ui.language") == "en" else "es"


# ---------------------------------------------------------------------------------------------------- wiring
def _translate(svc: Any, name: str, args: dict[str, Any]) -> Any:
    """A preparation is changed by a tool of the host, which cannot be rehearsed here: say directly what it means."""
    if name != "trip_preparation_set":
        return None
    trip = svc.tstore.find_trip(str(args.get("trip") or ""))["id"]
    base = f"preparations/{args.get('task') or uuid4().hex}"
    if not args.get("task"):
        entry = {"id": base.split("/")[1], "title": str(args.get("title") or "").strip(), "due": str(args.get("due") or ""), "done": bool(args.get("done"))}
        if not entry["title"]:
            raise PhileasError("invalid", "A preparation needs a title.")
        last = items_for(svc.tstore.trip(trip))
        changes = [{"op": "insert", "path": base, "after": entry, "position": {"after": last[-1]["id"] if last else None}}]
    elif args.get("remove"):
        changes = [{"op": "delete", "path": base}]
    else:
        changes = [{"path": f"{base}/{k}", "after": args[k]} for k in ("title", "due", "done") if args.get(k) is not None]
    return {"uri": f"hoard://hermes/trip/{trip}", "changes": changes}


def build(data_dir: Any, ctx: Callable[[], Any], *, call: Callable[[Any, str, dict], Any], tools: Any, app: str = "hermes",
          **options: Any) -> fam_proposals.Proposals:
    def label(kind: str) -> Callable[[Any, str], str]:
        def of(doc: Any, path: str) -> str:
            svc, parts = ctx(), fam_proposals.split_path(path)
            names = LABELS[_lang(svc)]
            if len(parts) < 2:
                return names.get(parts[0], parts[0]) if parts else ""
            row = next((x for x in (doc or {}).get(parts[0]) or [] if x["id"] == parts[1]), None)
            if parts[0] == "preparations":
                head = (row or {}).get("title") or names["preparation"]
            elif row is None:
                head = names["segment"]
            else:
                try:
                    head = notices.label(svc.tstore.segment(row["id"]), _lang(svc))
                except PhileasError:
                    head = KIND_LABELS.get(_lang(svc), {}).get(row["kind"], names["segment"])
            return f"{head} · {names.get(parts[2], parts[2])}" if len(parts) > 2 else head
        return of

    def things(name: str, args: dict[str, Any], result: Any) -> list[str]:
        svc, found = ctx(), []
        try:
            if args.get("segment"):
                trip = svc.tstore.segment(str(args["segment"])).get("trip_id")
                found += [f"hoard://{app}/trip/{trip}"] if trip else []
            if args.get("trip"):
                found.append(f"hoard://{app}/trip/" + svc.tstore.find_trip(str(args["trip"]))["id"])
            if args.get("shipment"):
                found.append(f"hoard://{app}/shipment/" + svc.store.find_shipment(str(args["shipment"]))["id"])
        except PhileasError:
            pass
        trips, shipments = _answered(name, result)
        return list(dict.fromkeys([*found, *(f"hoard://{app}/trip/{i}" for i in trips if i), *(f"hoard://{app}/shipment/{i}" for i in shipments if i)]))

    def near(name: str, args: dict[str, Any]) -> list[str]:
        """What a pasted mail, or a booking without a trip, may fall into."""
        svc = ctx()
        trips = [t["id"] for t in svc.tstore.trips(include_history=False)][-8:] if name in ("trip_paste", "mail_paste") or name == "segment_add" and not args.get("trip") else []
        shipments = [s["id"] for s in svc.store.shipments(active=True, limit=4 if trips else 10)] if name == "mail_paste" else []
        return [*(f"hoard://{app}/trip/{i}" for i in trips), *(f"hoard://{app}/shipment/{i}" for i in shipments)]

    proposals = fam_proposals.Proposals(data_dir, app=app, ctx=ctx, sandbox=lambda svc: svc.db.tx(), **options)
    proposals.kind("trip", load=load_trip, apply=apply_trip, whole=True, made=_made(lambda svc, i: svc.tstore.trip(i)), label=label("trip"), title=lambda svc, i: svc.tstore.trip(i).get("title") or i,
                   url=lambda i, path: f"/shipments/#/viaje/{i}?from=family")
    proposals.kind("shipment", load=load_shipment, apply=apply_shipment, whole=True, made=_made(lambda svc, i: svc.store.shipment(i)), label=label("shipment"),
                   title=lambda svc, i: (lambda s: s.get("label") or s.get("item") or s.get("tracking_number") or i)(svc.store.shipment(i)),
                   url=lambda i, path: f"/shipments/#/envio/{i}?from=family")
    proposals.tools(tools, call=call, rehearse=REHEARSE, covers=COVERS, things=things, near=near, propose=_translate)
    return proposals
