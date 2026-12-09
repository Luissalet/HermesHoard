"""Archive a travel itinerary as a document in the family library."""
import asyncio
import json
from urllib.parse import quote

from fastapi import HTTPException

from phileas_hoard.errors import PhileasError
from phileas_hoard.travel import notices
from phileas_hoard.travel.hubcalls import unwrap

from .preparations import TripRef
from .purchases import services
from .today import item


TOOL = {
    "name": "trip_itinerary_archive",
    "description": "Archive the current itinerary in the family document library and return its address.",
    "inputSchema": TripRef.model_json_schema(),
    "annotations": {"readOnlyHint": False, "idempotentHint": True},
}


def itinerary(svc, trip):
    lang = svc.travel.cfg().lang
    heading, origin, empty = (("Itinerary", "Original trip", "No segments scheduled.") if lang == "en"
                              else ("Itinerario", "Viaje de origen", "Sin tramos programados."))
    title = f"{heading} - {trip['title']}" if trip["title"] else heading
    source = item("trip", trip["id"], trip["title"])["uri"]
    dates = " / ".join(dict.fromkeys(day for day in (trip["start_date"], trip["end_date"]) if day))
    lines = []
    for segment in svc.tstore.segments(trip_id=trip["id"], include_cancelled=False):
        label = notices.label({**segment, "notes": ""}, lang)
        start = segment["dep_local"] or segment["start_date"]
        finish = segment["arr_local"] or segment["end_date"]
        when = " / ".join(dict.fromkeys(value for value in (start, finish) if value))
        lines.append("- " + " | ".join(part for part in (when, label) if part))
    header = [part for part in (title, trip["destination"], dates) if part]
    text = "\n".join([*header, "", *(lines or [empty]), "", f"{origin}: {source}"])
    return source, {"title": title[:160], "text": text}


async def archive(modules, trip_id, lock):
    async with lock:
        svc = services(modules, "shipments")
        try:
            trip = svc.tstore.trip(trip_id)
        except PhileasError as exc:
            raise HTTPException(404, detail="trip_not_found") from exc
        source, payload = itinerary(svc, trip)
        answer, _ = unwrap(await asyncio.to_thread(svc._hub_call, "kafka", "doc_add_text", payload))
        document = (answer or {}).get("documents") or []
        if not document or not document[0].get("id"):
            raise HTTPException(503, detail="documents_unavailable")
        result = {"uri": "hoard://kafka/document/" + quote(str(document[0]["id"]), safe=""), "source": source}
        module = modules["shipments"]
        if module.app is not None and not module.stopping:
            current = services(modules, "shipments")
            current.tstore.db.execute(
                "UPDATE trips SET extra = json_set(extra, '$.itinerary_document', json(?)) WHERE id = ?",
                (json.dumps(result), trip_id),
            )
        return {**result, "created": bool(answer.get("created"))}


def install(app, modules, lock):
    @app.post("/api/trip-itinerary-archive")
    async def create(args: TripRef):
        return await archive(modules, args.trip, lock)
