"""Publish collection dates to the family agenda and apply edits on return."""

import json
from datetime import date, datetime, time, timezone
from typing import Literal

from pydantic import AwareDatetime, BaseModel

from phileas_hoard.errors import PhileasError
from phileas_hoard.model import DELIVERED, RETURNED

from . import family_delivery as family
from . import preparation_agenda, segment_departure_agenda
from .expenses import lookup
from .purchase_handoffs import context
from .purchase_lines import ShipmentQuery
from .purchases import services


class AgendaSend(ShipmentQuery):
    project: family.TargetRef | None = None


class AgendaChange(BaseModel):
    key: str
    start: AwareDatetime
    end: AwareDatetime | None = None
    state: Literal["planned", "done", "cancelled"]
    original: family.Ref


Incoming = family.Envelope[AgendaChange]


def agenda(row):
    return (row.get("extra") or {}).get("pickup_agenda") or {}


def get(modules, args):
    _, row = lookup(modules, args.shipment)
    record = agenda(row)
    order = (row["extra"] or {}).get("purchase_order")
    receipt = record.get("receipt") or {}
    return {"result": receipt.get("result"), "change": record.get("change"),
            "has_project": bool((order or {}).get("project") or record.get("context"))}


def save_link(svc, shipment, transfer, receipt):
    record = agenda(svc.store.shipment(shipment))
    record.update({"context": transfer, "receipt": receipt})
    svc.store.db.execute("UPDATE shipments SET extra = json_set(extra, '$.pickup_agenda', json(?)) WHERE id = ?",
                         (json.dumps(record, ensure_ascii=False), shipment))


async def publish(modules, lock, args):
    async with lock:
        svc, row = lookup(modules, args.shipment)
        record = agenda(row)
        order = (row["extra"] or {}).get("purchase_order")
        transfer = record.get("context") or (context(order) if order and order.get("project") else None)
        if transfer is None:
            scope = {"sphere": "personal"}
            project = await family.resolve(args.project, scope) if args.project else None
            if project is None:
                return family.failed("", "missing_project")
            transfer = {"scope": scope, "project": project, "flow_id": "pickup:" + row["id"]}
        due = (row["pickup_deadline"] or "")[:10]
        try:
            start = datetime.combine(date.fromisoformat(due), time(12), tzinfo=timezone.utc).isoformat()
        except ValueError:
            return family.failed("", "missing_pickup_deadline")
        change = record.get("change") or {}
        state = "done" if row["status"] == DELIVERED else "cancelled" if row["status"] == RETURNED else change.get("state", "planned")
        title = "Collect parcel" if svc.setting("ui.language") == "en" else "Recoger paquete"
        label = row["label"] or row["item"] or row["merchant"]
        payload = {"key": "pickup", "caption": title + (" - " + label if label else ""), "start": start, "state": state}
        if (change.get("start") or "")[:10] == due:
            payload.update({key: change[key] for key in ("start", "end") if change.get(key)})
        origin = family.reference(row, "pickup-agenda")
        envelope = family.outgoing("agenda_put_milestone", origin, transfer, payload)
        return await family.deliver(svc, "people", "agenda_put_milestone", envelope,
                                    lambda receipt: save_link(svc, row["id"], transfer, receipt))


def apply(modules, args):
    target_trip = preparation_agenda.trip_id(args.payload.original.uri)
    if target_trip:
        return preparation_agenda.apply(modules, args, target_trip)
    if target_segment := segment_departure_agenda.segment_id(args.payload.original.uri):
        return segment_departure_agenda.apply(modules, args, target_segment)
    svc = services(modules, "shipments")
    store = svc.store
    change = args.payload
    shipment = family.shipment_id(change.original)

    def write():
        try:
            row = store.shipment(shipment)
        except PhileasError:
            return family.failed(args.request_id, "missing_milestone")
        record = agenda(row)
        if change.key != "pickup" or not record.get("receipt"):
            return family.failed(args.request_id, "missing_milestone")
        proposed = change.model_dump(mode="json", exclude={"original", "key"}, exclude_none=True)
        record["change"] = {**proposed, "request_id": args.request_id, "origin": args.origin.model_dump(exclude_none=True)}
        row = store.update_shipment(shipment, pickup_deadline=change.start.date().isoformat(),
                                    extra={**row["extra"], "pickup_agenda": record})
        return family.done(args.request_id, family.reference(row, "pickup-agenda"), key="pickup", **proposed)

    return family.once(store.db, "agenda_apply_change", args, write)


SCHEMAS = {"shipment_pickup_to_agenda": AgendaSend, "agenda_apply_change": Incoming}
TOOLS = [
    family.tool("shipment_pickup_to_agenda", "Publish a shipment collection milestone to the family agenda.", AgendaSend),
    family.tool("agenda_apply_change", "Apply an agenda edit to its original shipment pickup, trip preparation or segment departure reminder.", Incoming),
]


async def call(modules, lock, name, args):
    body = SCHEMAS[name].model_validate(args)
    if name == "agenda_apply_change":
        return apply(modules, body)
    return await publish(modules, lock, body)


def install(app, modules, lock):
    @app.get("/api/shipment-agenda")
    async def current(shipment: str):
        return get(modules, ShipmentQuery(shipment=shipment))

    @app.post("/api/shipment-agenda")
    async def send(args: AgendaSend):
        return await publish(modules, lock, args)

    @app.post("/api/shipment-agenda/change")
    @app.post("/api/trip-preparation-agenda/change")
    @app.post("/api/segment-departure-agenda/change")
    async def update(args: Incoming):
        return apply(modules, args)
