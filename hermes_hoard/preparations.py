"""Trip preparation tasks stored with the trip."""
import json
from datetime import date
from uuid import uuid4

from fastapi import HTTPException
from pydantic import BaseModel

from phileas_hoard.errors import PhileasError
from phileas_hoard.travel.preparations import items_for, summary

from .purchases import services


class TripRef(BaseModel):
    trip: str


class PreparationEdit(TripRef):
    task: str | None = None
    title: str | None = None
    done: bool | None = None
    due: str | None = None
    source: str | None = None
    remove: bool = False


class PreparationCopy(TripRef):
    source: str


TOOLS = [
    {"name": "trip_preparations", "description": "List preparation tasks and the pending count for a trip.",
     "inputSchema": TripRef.model_json_schema(), "annotations": {"readOnlyHint": True}},
    {"name": "trip_preparation_set", "description": "Add, date, rename, complete, reopen or remove a preparation task for a trip.",
     "inputSchema": PreparationEdit.model_json_schema(), "annotations": {"readOnlyHint": False}},
    {"name": "trip_preparation_sources", "description": "List other trips with preparations that can be copied.",
     "inputSchema": TripRef.model_json_schema(), "annotations": {"readOnlyHint": True}},
    {"name": "trip_preparations_copy", "description": "Reuse another trip's preparations and shift their due dates.",
     "inputSchema": PreparationCopy.model_json_schema(), "annotations": {"idempotentHint": True, "readOnlyHint": False}},
]


def project_context(trip):
    return (trip.get("extra") or {}).get("preparation_agenda_context")


def result(ident, tasks, today, trip=None):
    ordered = sorted(tasks, key=lambda task: (task["done"], task.get("due") or "9999"))
    data = {"trip": ident, "items": ordered, **summary(tasks, today)}
    if trip and project_context(trip):
        data["agenda_project"] = True
    return data


def lookup_trip(modules, ident):
    svc = services(modules, "shipments")
    try:
        return svc, svc.tstore.trip(ident)
    except PhileasError as exc:
        raise HTTPException(404, detail="trip_not_found") from exc


def persist(store, ident, tasks):
    store.db.execute("UPDATE trips SET extra = json_set(extra, '$.preparations', json(?)), updated_ts = ? WHERE id = ?",
                     (json.dumps(tasks, ensure_ascii=False), store.clock(), ident))


def sources(modules, args):
    svc, _ = lookup_trip(modules, args.trip)
    rows = []
    for trip in reversed(svc.tstore.trips()):
        tasks = items_for(trip)
        if trip["id"] != args.trip and tasks:
            rows.append({"trip": trip["id"], "title": trip.get("title") or "", "start": trip.get("start_date") or "", "count": len(tasks)})
    return {"items": rows}


def shifted_due(task, source, target):
    try:
        before = date.fromisoformat(source.get("start_date") or "")
        after = date.fromisoformat(target.get("start_date") or "")
        due = date.fromisoformat(task.get("due") or "")
        return (after + (due - before)).isoformat()
    except (ValueError, OverflowError):
        return ""


def copy_tasks(modules, args):
    svc, _ = lookup_trip(modules, args.trip)
    store = svc.tstore
    with store.db.transaction():
        _, target = lookup_trip(modules, args.trip)
        _, source = lookup_trip(modules, args.source)
        tasks = items_for(target)
        seen = {(task.get("copied_from") or {}).get("task") for task in tasks
                if (task.get("copied_from") or {}).get("trip") == args.source}
        added = []
        if args.source != args.trip:
            for task in items_for(source):
                if task["id"] in seen:
                    continue
                entry = {"id": uuid4().hex, "title": task["title"], "done": False,
                         "copied_from": {"trip": args.source, "task": task["id"]}}
                due = shifted_due(task, source, target)
                if due:
                    entry["due"] = due
                added.append(entry)
        if added:
            tasks.extend(added)
            persist(store, args.trip, tasks)
    return {**result(args.trip, tasks, svc.travel.today().isoformat(), target), "copied": len(added)}


def run(modules, args):
    svc, trip = lookup_trip(modules, args.trip)
    store = svc.tstore
    tasks = items_for(trip)
    today = svc.travel.today().isoformat()
    if type(args) is TripRef:
        return result(args.trip, tasks, today, trip)

    title = args.title.strip() if args.title is not None else None
    if title == "" or (args.task is None and (not title or args.remove)):
        raise HTTPException(422, detail="task_title_required")
    due = args.due.strip() if args.due is not None else None
    if due:
        try:
            due = date.fromisoformat(due).isoformat()
        except ValueError as exc:
            raise HTTPException(422, detail="invalid_preparation_date") from exc
    if args.task is None:
        task = {"id": uuid4().hex, "title": title, "done": bool(args.done)}
        if due:
            task["due"] = due
        if (args.source or "").startswith("hoard://"):
            known = next((item for item in tasks if item.get("source") == args.source), None)
            if known is not None:                      # the same thing sent twice is one preparation
                return result(args.trip, tasks, today, trip)
            task["source"] = args.source
        tasks.append(task)
    else:
        task = next((item for item in tasks if item["id"] == args.task), None)
        if task is None:
            raise HTTPException(404, detail="task_not_found")
        if args.remove:
            tasks.remove(task)
        else:
            if title is not None:
                task["title"] = title
            if args.done is not None:
                task["done"] = args.done
                task.pop("cancelled", None)
            if due is not None:
                task["due"] = due
    persist(store, args.trip, tasks)
    return result(args.trip, tasks, today, trip)


def install(app, modules):
    @app.get("/api/trips/{trip}/preparations")
    async def get(trip: str):
        return run(modules, TripRef(trip=trip))

    @app.post("/api/trip-preparations")
    async def edit(args: PreparationEdit):
        return run(modules, args)

    @app.get("/api/trips/{trip}/preparation-sources")
    async def source_trips(trip: str):
        return sources(modules, TripRef(trip=trip))

    @app.post("/api/trip-preparations/copy")
    async def copy(args: PreparationCopy):
        return copy_tasks(modules, args)
