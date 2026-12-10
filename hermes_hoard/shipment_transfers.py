"""Resume a shipment transfer using its original, stored family request."""

import json
from urllib.parse import urlsplit

from fastapi import HTTPException

from . import family_delivery as family
from . import pickup_agenda, purchase_handoffs
from .expenses import lookup
from .purchase_lines import ShipmentQuery
from .purchases import shipment_address


class TransferRef(ShipmentQuery):
    request_id: str


def describe(args):
    payload = args["payload"]
    if "place" in payload:
        destination = payload["place"]["uri"]
        return "receive_delivery_lines", urlsplit(destination).netloc, destination
    if "movement" in payload:
        return "reconcile_purchase", "ledger", payload["movement"]["uri"]
    return "agenda_put_milestone", "people", None


def receipt_transfers(svc):
    records = svc.store.db.query(
        """SELECT o.arguments, d.response FROM family_outbox AS o
        LEFT JOIN family_deliveries AS d ON d.request_id = o.request_id
        WHERE json_extract(o.arguments, '$.origin.locator') LIKE 'receipt:%'
        ORDER BY o.rowid DESC"""
    )
    by_receipt = {}
    for record in records:
        request = json.loads(record["arguments"])
        operation, app, destination = describe(request)
        if destination is None:
            continue
        response = json.loads(record["response"]) if record["response"] else {}
        origin = request["origin"]
        key = (origin["uri"], origin["locator"].removeprefix("receipt:"))
        by_receipt.setdefault(key, []).append({
            "request_id": request["request_id"], "operation": operation, "app": app, "destination": destination,
            "status": response.get("status", "unconfirmed"), "result": response.get("result"),
        })
    return by_receipt


def list_transfers(modules, args):
    svc, row = lookup(modules, args.shipment)
    uri = shipment_address(row["id"])["uri"]
    items = svc.store.db.query(
        """SELECT o.arguments, d.response FROM family_outbox AS o
        LEFT JOIN family_deliveries AS d ON d.request_id = o.request_id
        WHERE json_extract(o.arguments, '$.origin.uri') = ?
          AND COALESCE(json_extract(d.response, '$.status'), '') != 'done'
        ORDER BY o.rowid DESC""", (uri,),
    )
    transfers = []
    for item in items:
        request = json.loads(item["arguments"])
        operation, app, destination = describe(request)
        result = json.loads(item["response"]) if item["response"] else {}
        transfers.append({"request_id": request["request_id"], "operation": operation, "app": app,
                          "destination": destination, "locator": request["origin"].get("locator"),
                          "status": result.get("status", "unconfirmed"), "code": result.get("code")})
    return {"items": transfers}


async def resume(modules, lock, args):
    async with lock:
        svc, row = lookup(modules, args.shipment)
        uri = shipment_address(row["id"])["uri"]
        item = svc.store.db.one(
            "SELECT arguments FROM family_outbox WHERE request_id = ? AND json_extract(arguments, '$.origin.uri') = ?",
            (args.request_id, uri),
        )
        if item is None:
            raise HTTPException(404, detail="missing_transfer")
        request = json.loads(item["arguments"])
        operation, app, _ = describe(request)

        def remember(response):
            if operation == "agenda_put_milestone":
                context = {key: request[key] for key in ("flow_id", "scope", "project")}
                pickup_agenda.save_link(svc, row["id"], context, response)
            else:
                receipt = request["origin"]["locator"].removeprefix("receipt:")
                purchase_handoffs.remember(svc, row["id"], receipt, operation, response)

        return await family.deliver(svc, app, operation, request, remember)


TOOLS = [
    family.tool("shipment_transfers", "List pending or unconfirmed family transfers for a shipment.", ShipmentQuery, read_only=True),
    family.tool("shipment_transfer_resume", "Recover or continue a previously started family transfer.", TransferRef),
]


def install(app, modules, lock):
    @app.get("/api/shipment-transfers")
    async def current(shipment: str):
        return list_transfers(modules, ShipmentQuery(shipment=shipment))

    @app.post("/api/shipment-transfers")
    async def continue_transfer(args: TransferRef):
        return await resume(modules, lock, args)
