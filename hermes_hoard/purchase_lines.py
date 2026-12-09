"""Import ordered lines and record each partial delivery against its shipment."""

import json
from datetime import datetime, timezone
from decimal import Decimal

from fastapi import HTTPException
from pydantic import BaseModel, FiniteFloat, Field

from phileas_hoard.model import RETURNED

from . import family_delivery as family
from .expenses import lookup
from .purchases import services


class Increment(BaseModel):
    line_id: str
    quantity: FiniteFloat = Field(gt=0)


class QuantityLine(Increment):
    item: family.Ref
    unit: str


class PurchaseLine(QuantityLine):
    expected_minor: int | None = None


class PurchasePayload(BaseModel):
    lines: list[PurchaseLine] = Field(min_length=1)
    currency: str
    order_ref: str


Track = family.Envelope[PurchasePayload]


class ShipmentQuery(BaseModel):
    shipment: str


class ReceiptEdit(ShipmentQuery):
    request_id: str
    lines: list[Increment] = Field(min_length=1)


def track(modules, args):
    svc = services(modules, "shipments")
    store = svc.store
    payload = args.payload
    order_key = family.key([args.origin.uri, args.scope.model_dump(), args.project.uri, payload.order_ref, payload.currency.upper()])

    def write():
        existing = store.db.one("SELECT id FROM shipments WHERE json_extract(extra, '$.purchase_order.key') = ?", (order_key,))
        row = store.shipment(existing["id"]) if existing else None
        extra = (row["extra"] or {}) if row else {}
        previous = extra.get("purchase_order") or {}
        lines = {line["line_id"]: line for line in previous.get("lines", [])}
        lines.update({line.line_id: line.model_dump(mode="json", exclude_none=True) for line in payload.lines})
        order = {"key": order_key, "currency": payload.currency.upper(), "order_ref": payload.order_ref,
                 "origin": args.origin.model_dump(mode="json", exclude_none=True), "flow_id": args.flow_id,
                 "scope": args.scope.model_dump(exclude_none=True), "project": args.project.model_dump(exclude_none=True),
                 "lines": list(lines.values()), "receipts": previous.get("receipts", [])}
        new_extra = {**extra, "purchase_order": order}
        if row:
            row = store.update_shipment(row["id"], extra=new_extra)
        else:
            row = store.create_shipment(label=payload.order_ref, order_ref=payload.order_ref,
                                        currency=order["currency"], status="ordered", source="manual", extra=new_extra)
        return family.done(args.request_id, family.reference(row, "purchase-lines"), order_ref=payload.order_ref)

    return family.once(store.db, "track_purchase_lines", args, write)


def view(row):
    order = (row.get("extra") or {}).get("purchase_order")
    if not order:
        return None
    totals = {}
    for receipt in order["receipts"]:
        for line in receipt["lines"]:
            ident = line["line_id"]
            totals[ident] = totals.get(ident, Decimal(0)) + Decimal(str(line["quantity"]))
    lines = []
    for line in order["lines"]:
        received = totals.get(line["line_id"], Decimal(0))
        pending = max(Decimal(0), Decimal(str(line["quantity"])) - received)
        lines.append({**line, "received": float(received), "pending": float(pending)})
    return {**order, "lines": lines}


def pending_orders(store):
    rows = store.db.query(
        """SELECT id, label, order_ref, extra FROM shipments
        WHERE json_extract(extra, '$.purchase_order.key') IS NOT NULL
          AND archived = 0 AND history_only = 0 AND status != ?
        ORDER BY updated_ts DESC, id""", (RETURNED,),
    )
    pending = []
    for row in rows:
        order = view({"extra": json.loads(row["extra"])})
        lines = [line for line in order["lines"] if line["pending"] > 0]
        if lines:
            pending.append((row["id"], row["label"] or row["order_ref"], lines))
    return pending


def receive(modules, args):
    svc, _ = lookup(modules, args.shipment)
    store = svc.store

    def write():
        row = store.shipment(args.shipment)
        extra = row.get("extra") or {}
        order = extra.get("purchase_order")
        known = {line["line_id"]: line for line in order["lines"]} if order else {}
        if any(line.line_id not in known for line in args.lines):
            return family.failed(args.request_id, "missing_purchase_line")
        lines = [{**known[line.line_id], "quantity": line.quantity} for line in args.lines]
        for line in lines:
            line.pop("expected_minor", None)
        receipt = {"id": args.request_id, "received_at": datetime.now(timezone.utc).isoformat(), "lines": lines}
        order["receipts"].append(receipt)
        row = store.update_shipment(row["id"], extra=extra)
        return family.done(args.request_id, family.reference(row, "receipt:" + args.request_id), receipt=receipt)

    return family.once(store.db, "shipment_receive_lines", args, write)


def get(modules, args):
    _, row = lookup(modules, args.shipment)
    return {"order": view(row)}


def delivery_get(modules, args):
    svc = services(modules, "shipments")
    return family.status(svc.store.db, args.request_id)


OPERATIONS = {
    "track_purchase_lines": (Track, track, "Track ordered lines in a shipment and return its family reference."),
    "shipment_purchase_lines": (ShipmentQuery, get, "Read ordered, received and pending quantities and delivery receipts."),
    "shipment_receive_lines": (ReceiptEdit, receive, "Record a partial shipment receipt against its original purchase lines."),
    "family_delivery_get": (family.DeliveryQuery, delivery_get, "Recover a confirmed family delivery by request ID."),
}
TOOLS = [family.tool(name, description, schema, run in (get, delivery_get))
         for name, (schema, run, description) in OPERATIONS.items()]


def call(modules, name, args):
    schema, run, _ = OPERATIONS[name]
    return run(modules, schema.model_validate(args))


def install(app, modules):
    @app.get("/api/shipment-purchase-lines")
    async def quantities(shipment: str):
        return get(modules, ShipmentQuery(shipment=shipment))

    @app.post("/api/shipment-purchase-lines")
    async def import_order(args: Track):
        return track(modules, args)

    @app.post("/api/shipment-purchase-receipts")
    async def record(args: ReceiptEdit):
        return receive(modules, args)

    @app.get("/api/family-deliveries/{request_id}")
    async def recovery(request_id: str):
        return delivery_get(modules, family.DeliveryQuery(request_id=request_id))
