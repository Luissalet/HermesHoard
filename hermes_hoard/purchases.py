"""Carry a product or watcher into the shipment tracker."""
from urllib.parse import quote, unquote

from fastapi import HTTPException
from pydantic import BaseModel

from phileas_hoard import numbers
from phileas_hoard.errors import PhileasError
from tantalus_hoard.errors import TantalusError


class PurchaseShipment(BaseModel):
    source: str
    tracking_number: str = ""
    order_ref: str = ""


TOOL = {
    "name": "shipment_from_purchase",
    "description": "Create or open the shipment for a watched product or watcher. The tracking number is optional.",
    "inputSchema": PurchaseShipment.model_json_schema(),
    "annotations": {"readOnlyHint": False, "idempotentHint": True},
}


def services(modules, key):
    module = modules[key]
    if module.app is None or module.stopping:
        raise HTTPException(409, detail=f"{key}_disabled")
    return module.app.state.services


def purchase(modules, source):
    source = source.strip()
    prefix = "hoard://hermes/"
    kind, _, identifier = source.removeprefix(prefix).partition("/")
    if not source.startswith(prefix) or kind not in ("target", "watcher") or not identifier:
        raise HTTPException(404, detail="purchase_not_found")
    identifier = unquote(identifier)
    store = services(modules, "products").store
    try:
        if kind == "target":
            row = store.target(identifier)
            item = row.get("label") or row.get("last_title") or store.watcher(row["watcher_id"])["name"]
            merchant, url = row.get("retailer") or "", row["url"]
        else:
            row = store.watcher(identifier)
            item, merchant, url = row["name"], "", ""
    except TantalusError as exc:
        raise HTTPException(404, detail="purchase_not_found") from exc
    return {"source": f"hoard://hermes/{kind}/{quote(identifier, safe='')}", "item": item, "merchant": merchant, "merchant_url": url}


def shipment_address(ident):
    return {"uri": f"hoard://hermes/shipment/{quote(ident, safe='')}",
            "url": f"/shipments/#/envio/{quote(ident, safe='')}?from=family"}


def purchase_line_url(shipment, line_id):
    return shipment_address(shipment)["url"] + "&panel=purchase-lines&line=" + quote(line_id, safe="") + "&activity=1"


def package_record(row):
    return {**shipment_address(row["id"]), "shipment": row["id"],
            "title": row["label"] or row["item"] or row["tracking_number"],
            "tracking_number": row["tracking_number"]}


def register(modules, args):
    origin = purchase(modules, args.source)
    svc = services(modules, "shipments")
    store = svc.store
    number, order_ref = numbers.normalize(args.tracking_number), args.order_ref.strip()
    row = store.by_number(number) if number else None
    if row is None:
        candidate = store.db.one(
            "SELECT id FROM shipments WHERE order_ref = ? AND "
            "EXISTS (SELECT 1 FROM json_each(shipments.extra, '$.purchase_sources') WHERE value = ?) "
            "AND (tracking_number = '' OR tracking_number = ? OR ? = '') ORDER BY created_ts DESC LIMIT 1",
            (order_ref, origin["source"], number, number),
        )
        if candidate:
            row = store.shipment(candidate["id"])
    try:
        created = row is None
        if row is None and number:
            added = svc.add_manual(number, label=origin["item"], merchant=origin["merchant"])
            row = store.shipment(added["shipment"]["id"])
            created = added["created"]
        elif row is None:
            row = store.create_shipment(label=origin["item"], merchant=origin["merchant"], source="manual")
        elif number and not row["tracking_number"]:
            carrier, _ = numbers.classify(number)
            svc.edit(row["id"], {"tracking_number": number, "carrier": carrier or ""})
            row = store.shipment(row["id"])
    except PhileasError as exc:
        raise HTTPException(422, detail="invalid_tracking") from exc
    extra = row.get("extra") or {}
    sources = extra.get("purchase_sources", [])
    updates = {}
    if origin["source"] not in sources:
        updates["extra"] = {**extra, "purchase_sources": [*sources, origin["source"]]}
    for key in ("item", "merchant", "merchant_url"):
        if not row.get(key) and origin[key]:
            updates[key] = origin[key]
    if order_ref and not row.get("order_ref"):
        updates["order_ref"] = order_ref
    if updates:
        store.update_shipment(row["id"], **updates)
    return {"created": created, "shipment_id": row["id"], **shipment_address(row["id"])}


def install(app, modules):
    @app.get("/api/purchases/shipment")
    async def preview(source: str):
        return purchase(modules, source)

    @app.post("/api/purchases/shipment")
    async def create(args: PurchaseShipment):
        return register(modules, args)

    @app.get("/api/purchases/origins/{shipment}")
    async def origins(shipment: str):
        store = services(modules, "shipments").store
        try:
            row = store.shipment(shipment)
        except PhileasError as exc:
            raise HTTPException(404, detail="shipment_not_found") from exc
        return {"sources": (row.get("extra") or {}).get("purchase_sources", [])}
