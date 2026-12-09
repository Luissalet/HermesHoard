"""Pending preparations across trips, ordered by due date."""

from typing import Literal
from urllib.parse import quote

from pydantic import BaseModel

from phileas_hoard.travel.preparations import items_for

from .family_delivery import tool
from .today import item, read_section


View = Literal["all", "overdue", "upcoming", "undated"]


class BoardQuery(BaseModel):
    view: View = "all"
    offset: int = 0
    limit: int = 20


TOOL = tool("hermes_preparations_board", "List pending preparations across trips by due date.",
            BoardQuery, read_only=True)


def rows(svc, view):
    today = svc.travel.today().isoformat()
    result = []
    for trip in svc.tstore.trips(include_history=False):
        if trip["cancelled"]:
            continue
        for task in items_for(trip):
            if task["done"]:
                continue
            due = task.get("due") or ""
            group = ("overdue" if due < today else "upcoming") if due else "undated"
            if view != "all" and view != group:
                continue
            row = item("trip", trip["id"], task["title"], trip=trip["id"], task=task["id"],
                       trip_title=trip["title"] or "", date=due, state=group)
            row["url"] += "&panel=preparations&preparation=" + quote(task["id"], safe="")
            result.append(row)
    return sorted(result, key=lambda row: (row["date"] or "9999", row["trip"], row["task"]))


async def board(modules, args):
    offset = max(args.offset, 0)
    limit = min(100, max(args.limit, 1))
    result = await read_section(modules, "shipments", lambda svc: rows(svc, args.view), offset, limit)
    return {"offset": offset, "limit": limit, **result}


def install(app, modules):
    @app.get("/api/preparations/board")
    async def get(view: View = "all", offset: int = 0, limit: int = 20):
        return await board(modules, BoardQuery(view=view, offset=offset, limit=limit))
