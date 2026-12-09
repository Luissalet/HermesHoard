"""Read and publish the family card for a watch record."""
import asyncio

from fastapi import HTTPException
from pydantic import BaseModel

from tantalus_hoard import family_related
from tantalus_hoard.hoard_link import fam_know

from .purchases import services


class ProductRef(BaseModel):
    source: str


TOOLS = [
    {"name": "product_memory_get", "description": "Read the central memory card for a watcher or watched product.",
     "inputSchema": ProductRef.model_json_schema(), "annotations": {"readOnlyHint": True}},
    {"name": "product_memory_save", "description": "Publish a watcher or watched product to central memory.",
     "inputSchema": ProductRef.model_json_schema(), "annotations": {"readOnlyHint": False}},
]


async def run(modules, source, *, save):
    svc = services(modules, "products")
    record = family_related.question_for(svc, source)
    if record is None:
        raise HTTPException(404, detail="product_not_available")
    uri = record["uri"]
    scope = family_related.SCOPE
    if not save:
        receipt = await asyncio.to_thread(fam_know.get, uri, scope=scope, timeout_s=4)
        if not receipt.get("ok"):
            raise HTTPException(503, detail="memory_unavailable")
        cards = (receipt.get("result") or {}).get("items") or []
        card = next((entry for entry in cards if entry.get("uri") == uri), None)
        return {"uri": uri, "item": card, "cached": bool(receipt.get("cached"))}
    kind, ident = family_related.parse_uri(uri)
    if kind == "target":
        state = svc.store.target(ident).get("last_state")
    else:
        watcher = svc.store.watcher(ident)
        state = "enabled" if watcher["enabled"] else "paused"
    item = {"uri": uri, "kind": kind, "title": record["title"], "scope": scope, "by_app": "hermes",
            "meta": {"state": state}}
    receipt = await asyncio.to_thread(fam_know.remember, item, timeout_s=4)
    if receipt.get("queued"):
        return {"uri": uri, "saved": False, "queued": True}
    if not receipt.get("ok"):
        raise HTTPException(503, detail="memory_unavailable")
    return {"uri": uri, "saved": True, "queued": False}


def install(app, modules):
    @app.get("/api/products/memory")
    async def get(source: str):
        return await run(modules, source, save=False)

    @app.post("/api/products/memory")
    async def save(args: ProductRef):
        return await run(modules, args.source, save=True)
