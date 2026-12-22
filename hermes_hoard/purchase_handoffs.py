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


class InventoryBatch(ShipmentQuery):
    place: family.TargetRef
    package: str = ""


class LedgerSend(ReceiptRef):
    movement: family.TargetRef
    document: family.TargetRef | None = None
    payments: dict[str, int]


def transfer_identity(uri, receipt, target):
    return [uri, receipt, target.uri, target.locator]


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
    with svc.store.db.transaction():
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


async def deliver(modules, args, *, ledger):
    svc, row = lookup(modules, args.shipment)
    order, receipt, origin = from_receipt(svc, row, args.receipt)
    if not order.get("project"):
        raise HTTPException(422, detail="missing_purchase_project")
    target = args.movement if ledger else args.place
    app = urlsplit(target.uri).netloc
    if app not in (("ledger",) if ledger else ("homehoard", "cookhoard")):
        raise HTTPException(422, detail="wrong_destination")
    operation = "reconcile_purchase" if ledger else "receive_delivery_lines"
    identity = transfer_identity(origin["uri"], receipt["id"], target)
    transfer = context(order)
    envelope = family.outgoing(operation, origin, transfer, {}, identity=identity)

    def save(response):
        remember(svc, row["id"], args.receipt, operation, response)

    refused = family.rejected(family.status(svc.store.db, envelope["request_id"]))
    if not refused and svc.store.db.one("SELECT 1 FROM family_outbox WHERE request_id = ?", (envelope["request_id"],)):
        return await family.deliver(svc, app, operation, envelope, save)
    resolved = await family.resolve(target, order["scope"])
    if not resolved:
        raise HTTPException(422, detail="missing_destination_revision")
    inventory_items = order.get("inventory_items", {})
    received = [{"line_id": line["line_id"], "item": inventory_items.get(line["line_id"], line["item"]),
                 "quantity": line["quantity"], "unit": line["unit"], **({"label": line["title"]} if line.get("title") else {})}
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
    if refused:
        family.forget(svc.store.db, envelope["request_id"])
    return await family.deliver(svc, app, operation, envelope, save)


async def send_individual(modules, lock, args, *, ledger):
    async with lock:
        return await deliver(modules, args, ledger=ledger)


def inventory_attempts(svc, uri):
    rows = svc.store.db.query(
        """SELECT o.arguments, json_extract(d.response, '$.status') AS status,
                  COALESCE(json_extract(d.response, '$.retryable'), 1) AS retryable
           FROM family_outbox AS o LEFT JOIN family_deliveries AS d ON d.request_id = o.request_id
           WHERE json_extract(o.arguments, '$.origin.uri') = ?
             AND json_type(o.arguments, '$.payload.place.uri') = 'text'
           ORDER BY CASE json_extract(d.response, '$.status') WHEN 'done' THEN 0 WHEN 'failed' THEN 2 ELSE 1 END,
                    o.rowid DESC""",
        (uri,),
    )
    by_receipt = {}
    for row in rows:
        if row["status"] == "failed" and not row["retryable"]:
            continue  # Refused by the destination: the next attempt is built again from the receipt.
        request = json.loads(row["arguments"])
        ident = request["origin"]["locator"].removeprefix("receipt:")
        by_receipt.setdefault(ident, []).append((request, row["status"]))
    return by_receipt


async def deliver_inventory_batch_item(modules, svc, uri, args, attempts):
    operation = "receive_delivery_lines"
    identity = transfer_identity(uri, args.receipt, args.place)
    request_id = family.outgoing_request_id(operation, identity)
    has_active = any(status != "failed" for _, status in attempts)
    for request, status in attempts:
        if status == "failed" and has_active:
            continue
        place = request["payload"]["place"]
        if request["request_id"] == request_id or (
            place["uri"] == args.place.uri and (place.get("locator") or "") == (args.place.locator or "")
        ):
            def save(response):
                remember(svc, args.shipment, args.receipt, operation, response)

            return await family.deliver(svc, urlsplit(place["uri"]).netloc, operation, request, save)
    if has_active:
        return {"status": "skipped", "code": "other_inventory_location"}
    return await deliver(modules, args, ledger=False)


async def send_batch(modules, lock, args):
    async with lock:
        svc, row = lookup(modules, args.shipment)
        order = (row["extra"] or {}).get("purchase_order") or {}
        receipts = [receipt for receipt in order.get("receipts", []) if any(line["quantity"] > 0 for line in receipt["lines"])]
        if args.package:
            lookup(modules, args.package)
            linked = {entry["receipt_id"] for entry in svc.store.db.query(
                "SELECT receipt_id FROM shipment_receipt_packages WHERE shipment_id = ? AND package_id = ?",
                (args.shipment, args.package),
            )}
            receipts = [receipt for receipt in receipts if receipt["id"] in linked]
        if receipts and not order.get("project"):
            raise HTTPException(422, detail="missing_purchase_project")
        uri = family.reference(row, "purchase-lines")["uri"]
        attempts = inventory_attempts(svc, uri)
        items = []
        counts = dict.fromkeys(("done", "pending", "failed", "skipped"), 0)
        for receipt in receipts:
            ident = receipt["id"]
            body = InventorySend(shipment=args.shipment, receipt=ident, place=args.place)
            try:
                reply = await deliver_inventory_batch_item(modules, svc, uri, body, attempts.get(ident, ()))
            except HTTPException as error:
                reply = family.failed("", error.detail)
            items.append({"receipt": ident, **reply})
            status = reply.get("status")
            counts[status if status in counts else "failed"] += 1
        return {"items": items, "counts": counts}


BATCH_TOOL = family.tool("shipment_send_receipts_inventory", "Send the recorded receipts of an order or one tracked package to an inventory location.",
                        InventoryBatch)


OPERATIONS = {
    "shipment_send_delivery_lines": (InventorySend, False, "Send a specific receipt's quantities to a pantry or inventory location."),
    "shipment_reconcile_receipt": (LedgerSend, True, "Reconcile a receipt's paid lines with a ledger movement using minor units."),
}
TOOLS = [family.tool(name, description, schema) for name, (schema, _, description) in OPERATIONS.items()] + [BATCH_TOOL]


async def call(modules, lock, name, args):
    if name == BATCH_TOOL["name"]:
        return await send_batch(modules, lock, InventoryBatch.model_validate(args))
    schema, ledger, _ = OPERATIONS[name]
    return await send_individual(modules, lock, schema.model_validate(args), ledger=ledger)


def install(app, modules, lock):
    @app.post("/api/shipment-delivery-inventory")
    async def inventory(args: InventorySend):
        return await send_individual(modules, lock, args, ledger=False)

    @app.post("/api/shipment-delivery-inventory/batch")
    async def inventory_batch(args: InventoryBatch):
        return await send_batch(modules, lock, args)

    @app.post("/api/shipment-delivery-ledger")
    async def ledger(args: LedgerSend):
        return await send_individual(modules, lock, args, ledger=True)
