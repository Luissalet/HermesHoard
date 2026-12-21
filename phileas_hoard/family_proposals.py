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


def apply_trip(svc: Any, ref: fam_proposals.Ref, value: Any) -> Any:
    parts = ref.parts
    if len(parts) == 1:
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
            svc.travel.delete_segment(ident)
            return None
        if len(parts) == 2:
            fields = {k: v for k, v in value.items() if k in SEGMENT_INPUT and v not in (None, "", [])}
            return "segments/" + svc.travel.add_segment(trip=ref.id, **fields)["segment"]["id"]
        if parts[2] == "checkin_done":
            svc.travel.set_checkin_done(ident, bool(value))
        elif parts[2] != "@after":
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
    svc.edit(ref.id, {ref.parts[0]: value})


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
        return found

    proposals = fam_proposals.Proposals(data_dir, app=app, ctx=ctx, sandbox=lambda svc: svc.db.tx(), **options)
    proposals.kind("trip", load=load_trip, apply=apply_trip, label=label("trip"), title=lambda svc, i: svc.tstore.trip(i).get("title") or i,
                   url=lambda i, path: f"/shipments/#/viaje/{i}?from=family")
    proposals.kind("shipment", load=load_shipment, apply=apply_shipment, label=label("shipment"),
                   title=lambda svc, i: (lambda s: s.get("label") or s.get("item") or s.get("tracking_number") or i)(svc.store.shipment(i)),
                   url=lambda i, path: f"/shipments/#/envio/{i}?from=family")
    proposals.tools(tools, call=call, rehearse=REHEARSE, covers=COVERS, things=things, propose=_translate)
    return proposals
