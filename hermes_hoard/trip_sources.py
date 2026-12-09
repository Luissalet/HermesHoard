"""Attach family references selected while planning a trip."""

import json
from urllib.parse import urlsplit

from fastapi import HTTPException

from phileas_hoard.errors import PhileasError

from . import family_intake
from .preparations import TripRef
from .purchases import services


class SourceEdit(TripRef):
    source: str
    title: str = ""
    remove: bool = False


TOOLS = [
    {"name": "trip_family_search", "description": "Find family records to reference from a trip.",
     "inputSchema": family_intake.FamilyQuery.model_json_schema(), "annotations": {"readOnlyHint": True}},
    {"name": "trip_family_source_set", "description": "Attach or remove a family address from a trip.",
     "inputSchema": SourceEdit.model_json_schema(), "annotations": {"readOnlyHint": False, "idempotentHint": True}},
]


def change(modules, args):
    svc = services(modules, "shipments")
    try:
        trip = svc.tstore.trip(args.trip)
    except PhileasError as exc:
        raise HTTPException(404, detail="trip_not_found") from exc
    uri = args.source.strip()
    try:
        address = urlsplit(uri)
    except ValueError as exc:
        raise HTTPException(422, detail="invalid_family_address") from exc
    if address.scheme != "hoard" or not address.netloc or not address.path:
        raise HTTPException(422, detail="invalid_family_address")
    items = {entry["uri"]: entry for entry in (trip.get("extra") or {}).get("family_sources", [])}
    if args.remove:
        items.pop(uri, None)
    else:
        items[uri] = {"uri": uri, "title": args.title.strip() or items.get(uri, {}).get("title") or ""}
    sources = list(items.values())
    svc.tstore.db.execute(
        "UPDATE trips SET extra = json_set(extra, '$.family_sources', json(?)) WHERE id = ?",
        (json.dumps(sources, ensure_ascii=False), args.trip),
    )
    return {"items": sources}


def install(app, modules):
    @app.get("/api/trip-family-search")
    async def find(query: str):
        return await family_intake.search(modules, query, module="shipments")

    @app.post("/api/trip-family-sources")
    async def attach(args: SourceEdit):
        return change(modules, args)
