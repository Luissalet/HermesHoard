"""Find a family record and turn it into a watcher with its source attached."""
import asyncio

from fastapi import HTTPException
from pydantic import BaseModel

from tantalus_hoard.agent_tools import WatcherAddArgs, run_watcher_add
from tantalus_hoard.family_related import SCOPE
from tantalus_hoard.hoard_link import fam_know

from .purchases import services
from .today import item


class FamilyQuery(BaseModel):
    query: str


class FamilySource(BaseModel):
    source: str


TOOLS = [
    {"name": "watcher_family_search", "description": "Find records in the family memory to open or use as a watcher source.",
     "inputSchema": FamilyQuery.model_json_schema(), "annotations": {"readOnlyHint": True}},
    {"name": "watcher_from_family", "description": "Create or open the watcher for a family record, retaining the original address.",
     "inputSchema": FamilySource.model_json_schema(), "annotations": {"readOnlyHint": False, "idempotentHint": True}},
]


async def search(modules, query, module="products"):
    services(modules, module)
    if not query.strip():
        return {"items": []}
    answer = await asyncio.to_thread(fam_know.recall, query.strip(), scope=SCOPE, limit=20, timeout_s=4)
    if not answer.get("ok"):
        raise HTTPException(503, detail="memory_unavailable")
    cards = {}
    for hit in (answer.get("result") or {}).get("hits") or []:
        source = hit.get("uri") or ""
        uri = source.partition("#")[0]
        if uri.startswith("hoard://") and hit.get("title"):
            cards.setdefault(uri, {"uri": uri, "title": hit["title"]})
    return {"items": list(cards.values())[:10], "cached": bool(answer.get("cached"))}


async def create(modules, source):
    services(modules, "products")
    uri = source.strip().partition("#")[0]
    answer = await asyncio.to_thread(fam_know.get, uri, scope=SCOPE, timeout_s=4)
    if not answer.get("ok"):
        raise HTTPException(503, detail="memory_unavailable")
    card = next((entry for entry in (answer.get("result") or {}).get("items") or [] if entry.get("uri") == uri), None)
    if not card or not card.get("title"):
        raise HTTPException(404, detail="source_not_found")
    svc = services(modules, "products")
    receipt = run_watcher_add(svc, WatcherAddArgs.model_construct(name=card["title"][:200], source_ref=uri), family_owner="hermes")
    return {**item("watcher", receipt["watcher_id"], receipt["name"]), "existing": receipt["existing"], "source": uri}


def install(app, modules):
    @app.get("/api/watcher-sources")
    async def find(query: str):
        return await search(modules, query)

    @app.post("/api/watcher-sources")
    async def add(args: FamilySource):
        return await create(modules, args.source)
