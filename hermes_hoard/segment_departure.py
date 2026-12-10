"""Manage the owner's departure reminder separately from the booked itinerary."""

import json
from datetime import timezone
from typing import Literal

from fastapi import HTTPException
from pydantic import AwareDatetime, BaseModel

from phileas_hoard.errors import PhileasError

from . import family_delivery as family
from .purchases import services


class SegmentRef(BaseModel):
    segment: str


class DepartureEdit(SegmentRef):
    start: AwareDatetime | None = None
    state: Literal["planned", "done", "cancelled"] = "planned"


EDIT_TOOL = family.tool("segment_departure_set", "Set a segment's personal departure time or reminder state.", DepartureEdit)


def plan_for(segment):
    return (segment.get("extra") or {}).get("departure_plan") or {}


def lookup(modules, ident):
    svc = services(modules, "shipments")
    try:
        return svc, svc.tstore.segment(ident)
    except PhileasError as exc:
        raise HTTPException(404, detail="segment_not_found") from exc


def write(svc, segment, plan):
    svc.tstore.db.execute(
        "UPDATE segments SET extra = json_set(extra, '$.departure_plan', json(?)), updated_ts = ? WHERE id = ?",
        (json.dumps(plan, ensure_ascii=False), svc.clock(), segment),
    )


def edit(modules, args):
    svc = services(modules, "shipments")
    with svc.tstore.db.transaction():
        _, segment = lookup(modules, args.segment)
        plan = plan_for(segment)
        start = args.start.astimezone(timezone.utc).isoformat() if args.start is not None else plan.get("start")
        if not start:
            raise HTTPException(422, detail="departure_time_required")
        time_changed = start != plan.get("start")
        if time_changed:
            plan.pop("end", None)
        if time_changed or plan.get("state") != args.state:
            plan.pop("changed_from_agenda", None)
            plan.update(start=start, state=args.state)
            write(svc, args.segment, plan)
    return plan


def install(app, modules):
    @app.post("/api/segment-departure-plan")
    async def set_plan(args: DepartureEdit):
        return edit(modules, args)
