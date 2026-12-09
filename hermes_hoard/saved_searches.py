"""Queries explicitly saved by the user, independent of module lifetimes."""
import json

from fastapi import HTTPException
from pydantic import BaseModel

from phileas_hoard.hoard_link.atomic import write_json_atomic


class SavedSearch(BaseModel):
    query: str
    kind: str = ""
    remove: bool = False


TOOLS = [
    {"name": "hermes_saved_searches", "description": "List searches saved in Hermes, with their result types.",
     "inputSchema": {"type": "object", "properties": {}}, "annotations": {"readOnlyHint": True}},
    {"name": "hermes_saved_search_set", "description": "Save or remove a local search and its optional result type.",
     "inputSchema": SavedSearch.model_json_schema(), "annotations": {"readOnlyHint": False, "idempotentHint": True}},
]


def listing(path):
    try:
        return {"items": json.loads(path.read_text(encoding="utf-8"))}
    except FileNotFoundError:
        return {"items": []}


def change(path, args):
    query = " ".join(args.query.split())
    if not query:
        raise HTTPException(422, detail="missing_search_query")
    kind = args.kind.strip()
    items = listing(path)["items"]
    index = next((i for i, row in enumerate(items) if row["query"].casefold() == query.casefold() and row["kind"] == kind), None)
    if args.remove and index is not None:
        items.pop(index)
        write_json_atomic(path, items)
    elif not args.remove and index is None:
        items.insert(0, {"query": query, "kind": kind})
        write_json_atomic(path, items)
    return {"items": items}


def install(app, path):
    @app.get("/api/saved-searches")
    async def get():
        return listing(path)

    @app.post("/api/saved-searches")
    async def save(args: SavedSearch):
        return change(path, args)
