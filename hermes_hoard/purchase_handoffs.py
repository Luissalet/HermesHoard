"""Send the quantities or spending from a specific delivery to a family app."""

import json
from urllib.parse import urlsplit

from fastapi import HTTPException

from . import family_delivery as family
from .expenses import lookup
from .purchase_lines import ShipmentQuery


class ReceiptRef(ShipmentQuery):
    receipt: str


class InventorySend(ReceiptRef):
    place: family.TargetRef


class LedgerSend(ReceiptRef):
    movement: family.TargetRef
    document: family.TargetRef | None = None
    payments: dict[str, int]


def context(order):
    return {key: order[key] for key in ("flow_id", "scope", "project")}


def from_receipt(svc, row, ident):
    order = (row["extra"] or {}).get("purchase_order") or {}
    receipt = next((entry for entry in order.get("receipts", []) if entry["id"] == ident), None)
    registered = family.status(svc.store.db, ident)
    if receipt is None or registered["status"] != "done":
        raise HTTPException(404, detail="missing_receipt")
    origin = {**registered["result"]}
    if receipt.get("revision"):
        origin["revision"] = receipt["revision"]
    return order, receipt, origin


def remember(svc, shipment, receipt, operation, response):
    row = svc.store.shipment(shipment)
    extra = row["extra"]
    match = next(entry for entry in extra["purchase_order"]["receipts"] if entry["id"] == receipt)
    handoff = {**response, "operation": operation}
    if operation == "reconcile_purchase":
        sent = svc.store.db.one("SELECT arguments FROM family_outbox WHERE request_id = ?", (response["request_id"],))
        document = json.loads(sent["arguments"])["payload"].get("document") if sent else None
        if document:
            handoff["document"] = document
    match.setdefault("handoffs", {})[response["request_id"]] = handoff
    svc.store.update_shipment(shipment, extra=extra)


async def deliver(modules, lock, args, *, ledger):
    async with lock:
        svc, row = lookup(modules, args.shipment)
        order, receipt, origin = from_receipt(svc, row, args.receipt)
        if not order.get("project"):
            raise HTTPException(422, detail="missing_purchase_project")
        target = args.movement if ledger else args.place
        app = urlsplit(target.uri).netloc
        if app not in (("ledger",) if ledger else ("homehoard", "cookhoard")):
            raise HTTPException(422, detail="wrong_destination")
        operation = "reconcile_purchase" if ledger else "receive_delivery_lines"
        identity = [origin["uri"], receipt["id"], target.uri, target.locator]
        transfer = context(order)
        envelope = family.outgoing(operation, origin, transfer, {}, identity=identity)

        def save(response):
            remember(svc, row["id"], args.receipt, operation, response)

        if svc.store.db.one("SELECT 1 FROM family_outbox WHERE request_id = ?", (envelope["request_id"],)):
            return await family.deliver(svc, app, operation, envelope, save)
        resolved = await family.resolve(target, order["scope"])
        if not resolved:
            raise HTTPException(422, detail="missing_destination_revision")
        inventory_items = order.get("inventory_items", {})
        received = [{"line_id": line["line_id"], "item": inventory_items.get(line["line_id"], line["item"]),
                     "quantity": line["quantity"], "unit": line["unit"]}
                    for line in receipt["lines"] if line["quantity"] > 0]
        if ledger:
            quantities = {}
            for line in received:
                ident = line["line_id"]
                quantities[ident] = {**line, "quantity": quantities.get(ident, {}).get("quantity", 0) + line["quantity"]}
            lines = [{"line_id": ident, "item": line["item"], "unit": line["unit"], "received": line["quantity"],
                      "paid_minor": args.payments[ident]} for ident, line in quantities.items() if args.payments.get(ident, 0) > 0]
            if not lines:
                raise HTTPException(422, detail="missing_payments")
            payload = {"lines": lines, "movement": resolved, "currency": order["currency"]}
            if args.document:
                document = await family.resolve(args.document, order["scope"])
                if not document:
                    raise HTTPException(422, detail="missing_document_revision")
                payload["document"] = document
        else:
            if not received:
                raise HTTPException(422, detail="missing_received_quantities")
            payload = {"shipment": origin, "lines": received, "received_at": receipt["received_at"], "place": resolved}
        envelope["payload"] = payload
        return await family.deliver(svc, app, operation, envelope, save)


OPERATIONS = {
    "shipment_send_delivery_lines": (InventorySend, False, "Send a specific receipt's quantities to a pantry or inventory location."),
    "shipment_reconcile_receipt": (LedgerSend, True, "Reconcile a receipt's paid lines with a ledger movement using minor units."),
}
TOOLS = [family.tool(name, description, schema) for name, (schema, _, description) in OPERATIONS.items()]


async def call(modules, lock, name, args):
    schema, ledger, _ = OPERATIONS[name]
    return await deliver(modules, lock, schema.model_validate(args), ledger=ledger)


def install(app, modules, lock):
    @app.post("/api/shipment-delivery-inventory")
    async def inventory(args: InventorySend):
        return await deliver(modules, lock, args, ledger=False)

    @app.post("/api/shipment-delivery-ledger")
    async def ledger(args: LedgerSend):
        return await deliver(modules, lock, args, ledger=True)
