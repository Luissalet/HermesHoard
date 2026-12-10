"""Round-trip delivery of personal departure reminders with the family agenda."""

import json
from datetime import timezone
from urllib.parse import quote, unquote

from fastapi import HTTPException

from phileas_hoard.travel import notices

from . import family_delivery as family
from . import preparation_agenda
from . import segment_departure as departure
from .destination_search import find_destinations
from .purchases import services


KEY = "departure-plan"


class DepartureSend(departure.SegmentRef):
    project: family.TargetRef | None = None


TOOL = family.tool("segment_departure_to_agenda", "Publish a segment's departure reminder to the family agenda.", DepartureSend)


def segment_id(uri):
    for prefix in ("hoard://hermes/segment/", "hoard://phileas/segment/"):
        if uri.startswith(prefix):
            return unquote(uri[len(prefix):])
    return ""


def reference(segment):
    return {"uri": "hoard://hermes/segment/" + quote(segment["id"], safe=""),
            "locator": KEY, "revision": str(segment["updated_ts"])}


async def context_for(svc, segment, target):
    if segment.get("trip_id"):
        trip = svc.tstore.trip(segment["trip_id"])
        context = await preparation_agenda.project_for(trip, target)
    else:
        scope = {"sphere": "personal"}
        project = await family.resolve(target, scope) if target else None
        context = {"scope": scope, "project": project} if project else None
    if context:
        return {**context, "flow_id": "departure:" + segment["id"]}
    return None


async def publish(modules, lock, args):
    async with lock:
        svc, segment = departure.lookup(modules, args.segment)
        plan = departure.plan_for(segment)
        if not plan.get("start"):
            return family.failed("", "missing_departure_time")
        context = plan.get("agenda_context") or await context_for(svc, segment, args.project)
        if not context:
            return family.failed("", "missing_project")
        db = svc.tstore.db
        db.execute("UPDATE segments SET extra = json_set(extra, '$.departure_plan.agenda_context', json(?)) WHERE id = ?",
                   (json.dumps(context), args.segment))
        lang = svc.travel.cfg().lang
        caption = "Departure reminder" if lang == "en" else "Aviso de salida"
        payload = {"key": KEY, "caption": caption + " · " + notices.label(segment, lang),
                   "start": plan["start"], "state": plan["state"]}
        if plan.get("end"):
            payload["end"] = plan["end"]
        envelope = family.outgoing("agenda_put_milestone", reference(segment), context, payload)

        def remember(receipt):
            db.execute("UPDATE segments SET extra = json_set(extra, '$.departure_plan.agenda_receipt', json(?)) WHERE id = ?",
                       (json.dumps(receipt), args.segment))

        return await family.deliver(svc, "people", "agenda_put_milestone", envelope, remember)


def apply(modules, args, ident):
    svc = services(modules, "shipments")
    change = args.payload

    def write():
        try:
            _, segment = departure.lookup(modules, ident)
        except HTTPException:
            return family.failed(args.request_id, "missing_milestone")
        plan = departure.plan_for(segment)
        if change.key != KEY or not plan.get("agenda_receipt"):
            return family.failed(args.request_id, "missing_milestone")
        plan.update(start=change.start.astimezone(timezone.utc).isoformat(), state=change.state,
                    changed_from_agenda=args.request_id)
        if change.end is None:
            plan.pop("end", None)
        else:
            plan["end"] = change.end.astimezone(timezone.utc).isoformat()
        departure.write(svc, ident, plan)
        details = {key: plan[key] for key in ("start", "end", "state") if key in plan}
        return family.done(args.request_id, reference(svc.tstore.segment(ident)), key=KEY, **details)

    return family.once(svc.tstore.db, "agenda_apply_change", args, write)


def install(app, modules, lock):
    @app.post("/api/segment-departure-agenda")
    async def send(args: DepartureSend):
        return await publish(modules, lock, args)

    @app.get("/api/segment-departure-projects")
    async def projects(query: str):
        return await find_destinations(query, "project", {"sphere": "personal"})
