"""Short, independent views of the work that is due in Hermes."""
import asyncio
from datetime import date
from urllib.parse import quote

from fastapi import HTTPException

from phileas_hoard.action import action_required, sort_key as action_sort_key
from phileas_hoard.model import OUT_FOR_DELIVERY

TOOL = {
    "name": "hermes_today",
    "description": "See today's parcels, travel preparations and product alerts with their exact family addresses.",
    "inputSchema": {"type": "object", "properties": {}},
    "annotations": {"readOnlyHint": True},
}

ROUTES = {
    "shipment": "/shipments/#/envio/",
    "trip": "/shipments/#/viaje/",
    "segment": "/shipments/#/tramo/",
    "watcher": "/products/#/watchers/",
    "target": "/products/#/target/",
}


def item(kind, ident, title, **metadata):
    encoded = quote(str(ident), safe="")
    return {"kind": kind, "title": title or "", "uri": f"hoard://hermes/{kind}/{encoded}",
            "url": ROUTES[kind] + encoded + "?from=family", **metadata}


def shipments(svc):
    today = date.fromtimestamp(svc.clock())
    arrivals, actions = [], []
    for row in svc.store.shipments(active=True, limit=300):
        action = action_required(row, today)
        label = row["label"] or row["item"] or row["merchant"]
        if action:
            actions.append(item("shipment", row["id"], label, action=action, date=action["deadline"]))
        elif row["status"] == OUT_FOR_DELIVERY or row["eta_likely"] == today.isoformat():
            arrivals.append(item("shipment", row["id"], label, reason="arrival", date=row["eta_likely"]))
    actions.sort(key=action_sort_key)
    for row in actions:
        row["reason"] = row.pop("action")["kind"]
    return actions + arrivals


def travel(svc):
    view = svc.travel.overview()
    checkins = [item("segment", s["segment_id"], s["label"], reason="checkin", date=s["dep_local"])
                for s in view["checkins"] if s["state"] in ("open", "unknown_open")]
    trips = view["ongoing"] + view["upcoming"]
    return checkins + [
        item("trip", trip["id"], trip["title"], reason="preparations" if trip["preparations_pending"] else "trip",
             date=trip["start_date"], pending=trip["preparations_pending"])
        for trip in trips if trip["preparations_pending"] or trip in view["ongoing"] or trip == view["next_trip"]
    ]


def products(svc):
    events = svc.store.events(statuses=["confirmed"], unseen=True, limit=30, active_watchers_only=True, current_offers_only=True)
    records = {}
    for event in events:
        kind, ident = ("target", event["target_id"]) if event["target_id"] else ("watcher", event["watcher_id"])
        if ident:
            records.setdefault((kind, ident), item(kind, ident, event["title"], reason=event["type"]))
    return list(records.values())


SECTIONS = {
    "shipments": ("shipments", shipments),
    "travel": ("shipments", travel),
    "products": ("products", products),
}


async def section(modules, key):
    module_key, read = SECTIONS[key]
    module = modules[module_key]
    app = module.app
    if app is None or module.stopping:
        return {"state": "off", "items": [], "count": 0}
    try:
        rows = await asyncio.to_thread(read, app.state.services)
    except Exception:
        if module.stopping or module.app is not app:
            return {"state": "off", "items": [], "count": 0}
        return {"state": "error", "items": [], "count": 0}
    return {"state": "ready", "items": rows[:4], "count": len(rows)}


async def all_sections(modules):
    return dict(zip(SECTIONS, await asyncio.gather(*(section(modules, key) for key in SECTIONS))))


def install(app, modules):
    @app.get("/api/today")
    async def today():
        return await all_sections(modules)

    @app.get("/api/today/{key}")
    async def part(key: str):
        if key not in SECTIONS:
            raise HTTPException(404, detail="unknown_section")
        return await section(modules, key)
