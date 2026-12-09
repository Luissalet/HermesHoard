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
    remove: bool = False


TOOLS = [
    {"name": "trip_preparations", "description": "List preparation tasks and the pending count for a trip.",
     "inputSchema": TripRef.model_json_schema(), "annotations": {"readOnlyHint": True}},
    {"name": "trip_preparation_set", "description": "Add, date, rename, complete, reopen or remove a preparation task for a trip.",
     "inputSchema": PreparationEdit.model_json_schema(), "annotations": {"readOnlyHint": False}},
]


def result(ident, tasks, today):
    ordered = sorted(tasks, key=lambda task: (task["done"], task.get("due") or "9999"))
    return {"trip": ident, "items": ordered, **summary(tasks, today)}


def run(modules, args):
    svc = services(modules, "shipments")
    store = svc.tstore
    try:
        trip = store.trip(args.trip)
    except PhileasError as exc:
        raise HTTPException(404, detail="trip_not_found") from exc
    tasks = items_for(trip)
    today = svc.travel.today().isoformat()
    if type(args) is TripRef:
        return result(args.trip, tasks, today)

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
            if due is not None:
                task["due"] = due
    store.db.execute("UPDATE trips SET extra = json_set(extra, '$.preparations', json(?)), updated_ts = ? WHERE id = ?",
                     (json.dumps(tasks, ensure_ascii=False), store.clock(), args.trip))
    return result(args.trip, tasks, today)


def install(app, modules):
    @app.get("/api/trips/{trip}/preparations")
    async def get(trip: str):
        return run(modules, TripRef(trip=trip))

    @app.post("/api/trip-preparations")
    async def edit(args: PreparationEdit):
        return run(modules, args)
