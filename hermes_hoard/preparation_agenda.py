"""Publish dated preparations to the family agenda and apply edits on return."""

import json
from datetime import date, datetime, time, timezone
from urllib.parse import quote, unquote

from fastapi import HTTPException

from phileas_hoard.travel.preparations import items_for

from . import family_delivery as family
from .preparations import TripRef, lookup_trip, persist, project_context, result
from .purchases import services


class PreparationBatch(TripRef):
    project: family.TargetRef | None = None


class PreparationSend(PreparationBatch):
    task: str


TOOL = family.tool("trip_preparation_to_agenda", "Publish a dated trip preparation to the family agenda.", PreparationSend)
BATCH_TOOL = family.tool("trip_preparations_to_agenda", "Publish all pending dated preparations for a trip.", PreparationBatch)


def task_reference(trip, task):
    return {"uri": "hoard://hermes/trip/" + quote(trip["id"], safe=""),
            "locator": "preparation:" + task["id"], "revision": str(trip["updated_ts"])}


def trip_id(uri):
    for prefix in ("hoard://hermes/trip/", "hoard://phileas/trip/"):
        if uri.startswith(prefix):
            return unquote(uri[len(prefix):])
    return ""


async def project_for(trip, target):
    known = project_context(trip)
    if known:
        return known
    scope = {"sphere": "personal"}
    if target is None:
        for source in (trip.get("extra") or {}).get("family_sources", []):
            if source["uri"].startswith("hoard://atlas/project/"):
                target = family.TargetRef(uri=source["uri"])
                break
    project = await family.resolve(target, scope) if target else None
    return {"scope": scope, "project": project, "flow_id": "preparations:" + trip["id"]} if project else None


async def publish(modules, lock, args, *, include_preparations=True):
    async with lock:
        svc, trip = lookup_trip(modules, args.trip)
        task = next((entry for entry in items_for(trip) if entry["id"] == args.task), None)
        if task is None:
            raise HTTPException(404, detail="task_not_found")
        try:
            due = date.fromisoformat(task.get("due") or "")
        except ValueError:
            return family.failed("", "missing_preparation_date")
        transfer = await project_for(trip, args.project)
        if not transfer:
            return family.failed("", "missing_project")
        db = svc.tstore.db
        db.execute("UPDATE trips SET extra = json_set(extra, '$.preparation_agenda_context', json(?)) WHERE id = ?",
                   (json.dumps(transfer, ensure_ascii=False), args.trip))
        origin = task_reference(trip, task)
        state = "cancelled" if task.get("cancelled") else "done" if task["done"] else "planned"
        start = datetime.combine(due, time(12), tzinfo=timezone.utc).isoformat()
        payload = {"key": origin["locator"], "caption": task["title"], "start": start, "state": state}
        change = (task.get("agenda") or {}).get("change") or {}
        if (change.get("start") or "")[:10] == due.isoformat():
            payload.update({key: change[key] for key in ("start", "end") if change.get(key)})
        envelope = family.outgoing("agenda_put_milestone", origin, transfer, payload)

        def remember(receipt):
            current = svc.tstore.trip(args.trip)
            tasks = items_for(current)
            entry = next((entry for entry in tasks if entry["id"] == args.task), None)
            if entry is not None:
                entry.setdefault("agenda", {})["receipt"] = receipt
                db.execute("UPDATE trips SET extra = json_set(extra, '$.preparations', json(?)) WHERE id = ?",
                           (json.dumps(tasks, ensure_ascii=False), args.trip))

        reply = await family.deliver(svc, "people", "agenda_put_milestone", envelope, remember)
        if not include_preparations:
            return reply
        current = svc.tstore.trip(args.trip)
        return {**reply, "preparations": result(args.trip, items_for(current), svc.travel.today().isoformat(), current)}


async def publish_batch(modules, lock, args):
    svc, trip = lookup_trip(modules, args.trip)
    tasks = sorted((entry for entry in items_for(trip) if entry.get("due") and not entry["done"]),
                   key=lambda entry: entry["due"])
    transfers = []
    counts = {"done": 0, "pending": 0, "failed": 0}
    for task in tasks:
        body = PreparationSend(trip=args.trip, task=task["id"], project=args.project)
        try:
            reply = await publish(modules, lock, body, include_preparations=False)
        except HTTPException as exc:
            reply = family.failed("", exc.detail)
        if not transfers and reply.get("code") == "missing_project":
            return reply
        transfers.append({"task": task["id"], **reply})
        counts[reply["status"] if reply.get("status") in counts else "failed"] += 1
    current = svc.tstore.trip(args.trip)
    return {"items": transfers, "counts": counts,
            "preparations": result(args.trip, items_for(current), svc.travel.today().isoformat(), current)}


def apply(modules, args, ident):
    svc = services(modules, "shipments")
    store = svc.tstore
    change = args.payload

    def write():
        try:
            _, trip = lookup_trip(modules, ident)
        except HTTPException:
            return family.failed(args.request_id, "missing_milestone")
        tasks = items_for(trip)
        task = next((entry for entry in tasks if "preparation:" + entry["id"] == change.key), None)
        if task is None or not (task.get("agenda") or {}).get("receipt"):
            return family.failed(args.request_id, "missing_milestone")
        proposed = change.model_dump(mode="json", exclude={"original", "key"}, exclude_none=True)
        task["due"] = change.start.date().isoformat()
        task["done"] = change.state != "planned"
        task["cancelled"] = change.state == "cancelled"
        task["agenda"]["change"] = {**proposed, "request_id": args.request_id}
        persist(store, ident, tasks)
        return family.done(args.request_id, task_reference(store.trip(ident), task), key=change.key, **proposed)

    return family.once(store.db, "agenda_apply_change", args, write)


def install(app, modules, lock):
    @app.post("/api/trip-preparation-agenda")
    async def send(args: PreparationSend):
        return await publish(modules, lock, args)

    @app.post("/api/trip-preparation-agenda/batch")
    async def batch(args: PreparationBatch):
        return await publish_batch(modules, lock, args)
