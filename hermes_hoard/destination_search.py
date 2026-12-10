"""Find records suitable for a shipment's family handoff."""

import asyncio
from typing import Literal
from urllib.parse import urlsplit

from fastapi import HTTPException

from . import family_delivery as family
from .expenses import lookup
from .family_intake import fam_know
from .purchase_lines import ShipmentQuery


Destination = Literal["inventory", "ledger", "project", "document", "inventory_item"]
KINDS = {
    "inventory": {"homehoard": {"collection", "room", "location", "zone", "shelf"},
                  "cookhoard": {"pantry", "location"}},
    "ledger": {"ledger": {"tx"}},
    "project": {"atlas": {"project"}},
    "document": {"kafka": {"document"}, "atlas": {"file"}},
    "inventory_item": {"homehoard": {"item"}, "cookhoard": {"item", "ingredient"}},
}


class DestinationQuery(ShipmentQuery):
    kind: Destination
    query: str


async def search(modules, args):
    _, shipment = lookup(modules, args.shipment)
    extra = shipment.get("extra") or {}
    order = extra.get("purchase_order") or {}
    return await find_destinations(args.query, args.kind, order.get("scope") or {"sphere": "personal"})


async def find_destinations(query, destination, scope):
    if not query.strip():
        return {"items": []}
    answer = await asyncio.to_thread(fam_know.recall, query.strip(), scope=scope, limit=30, timeout_s=4)
    if not answer.get("ok"):
        raise HTTPException(503, detail="memory_unavailable")
    choices = {}
    for hit in (answer.get("result") or {}).get("hits", []):
        uri = (hit.get("uri") or "").partition("#")[0]
        try:
            address = urlsplit(uri)
        except ValueError:
            continue
        kind = address.path.lstrip("/").partition("/")[0]
        if address.scheme == "hoard" and kind in KINDS[destination].get(address.netloc, set()):
            ref = {"uri": uri, "revision": str(hit.get("revision") or "")}
            locator = hit.get("locator")
            if locator:
                ref["locator"] = locator
            choices.setdefault(uri, {"title": hit.get("title") or uri, "ref": ref, "app": address.netloc})
    return {"items": list(choices.values())[:8]}


TOOL = family.tool("shipment_destination_search", "Find an inventory location or item, ledger movement, project or supporting document by name.",
                   DestinationQuery, read_only=True)


def install(app, modules):
    @app.get("/api/shipment-destinations")
    async def find(shipment: str, kind: Destination, query: str):
        return await search(modules, DestinationQuery(shipment=shipment, kind=kind, query=query))
