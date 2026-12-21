"""One answer with everything the home page shows: what needs the person now, what is on its way and the trip in hand.

The page keeps the last answer on the phone, so it carries what is needed without a network: booking references, seats,
addresses, the pickup code and the addresses of the trip's files.
"""
import asyncio
from datetime import date, datetime

from phileas_hoard.model import DELIVERED
from phileas_hoard.travel.model import CANCELLED
from phileas_hoard.travel.preparations import items_for

from . import today

SOON_DAYS = 7
SEGMENT = ("id", "kind", "kind_label", "label", "number", "carrier", "provider", "booking_ref", "from_code", "from_name", "from_city_label", "to_code", "to_name",
           "to_city_label", "dep_local", "arr_local", "dep_ts", "arr_ts", "dep_tz", "start_date", "end_date", "terminal", "gate", "seat", "coach",
           "travel_class", "passengers", "address", "notes", "checkin_done", "status")

TOOL = {
    "name": "hermes_board",
    "description": "The home page: what needs the person now, parcels on their way, offers and the trip in hand.\n"
                   "Portada de Hermes: lo pendiente, los envíos en camino, las ofertas y el viaje de ahora.",
    "inputSchema": {"type": "object", "properties": {}},
    "annotations": {"readOnlyHint": True, "idempotentHint": True},
}


def parcels(svc):
    needs, coming, seen = [], [], set()
    for row in today.shipments(svc):
        ident = row["uri"].rsplit("/", 1)[1]
        card = svc.card(svc.store.shipment(ident))
        seen.add(ident)
        row.update(id=ident, shop=card["merchant"], carrier=card["carrier_name"], number=card["tracking_number"], tracking=card["tracking_url"],
                   said=card["status_text"] or card["status_label"], place=card["pickup_place"], code=card["pickup_code"],
                   arrived=card["status"] == DELIVERED)
        (coming if row["reason"] == "arrival" else needs).append(row)
    for shipment in svc.store.shipments(active=True, limit=300):
        if shipment["id"] in seen:
            continue
        card = svc.card(shipment)
        coming.append({**today.item("shipment", shipment["id"], card["label"] or card["item"] or card["merchant"]), "reason": "coming", "id": shipment["id"],
                       "date": card["eta_likely"], "date_from": card["eta_from"], "date_to": card["eta_to"], "shop": card["merchant"],
                       "carrier": card["carrier_name"], "number": card["tracking_number"], "tracking": card["tracking_url"],
                       "said": card["status_text"] or card["status_label"], "at": card["last_location"], "late": card["late"]})
    coming.sort(key=lambda row: row.get("date") or "9999")
    return needs, coming


def trip_in_hand(svc, view):
    card = view["ongoing"][0] if view["ongoing"] else None
    if card is None and view["next_trip"] and (view["next_trip"]["days_to_go"] or 0) <= SOON_DAYS:
        card = view["next_trip"]
    if card is None:
        return None
    detail = svc.travel.trip_detail(card["id"])
    segments = []
    for seg in detail["segments"]:
        if seg["status"] == CANCELLED:
            continue
        links = [link for link in seg.get("links") or [] if link.get("url")]
        check = seg.get("checkin") or {}
        segments.append({**{k: seg.get(k) for k in SEGMENT}, "url": today.ROUTES["segment"] + seg["id"] + "?from=family",
                         "checkin": {"state": check.get("state"), "opens_ts": check.get("opens_ts"), "closes_ts": check.get("closes_ts")} if check.get("applies") else None,
                         "checkin_url": next((link["url"] for link in links if link.get("kind") == "checkin"), "")})
    segments.sort(key=lambda s: (s["dep_ts"] or 0, s["dep_local"] or s["start_date"] or ""))
    return {**{k: card[k] for k in ("id", "title", "start_date", "end_date", "status", "days_to_go", "notes")},
            "url": today.ROUTES["trip"] + card["id"], "segments": segments, "files": detail["files"],
            "preparations": items_for(svc.tstore.trip(card["id"]))}


def shipments_side(svc):
    needs, coming = parcels(svc)
    view = svc.travel.overview(all_upcoming=True)
    hand = trip_in_hand(svc, view)
    for reminder in today.departure_reminders(svc):
        needs.insert(0, {**reminder, "id": reminder["uri"].rsplit("/", 1)[1]})
    for check in view["checkins"]:
        if check["state"] in ("open", "unknown_open"):
            seg = next((s for s in (hand or {}).get("segments", []) if s["id"] == check["segment_id"]), {})
            needs.insert(0, {**today.item("segment", check["segment_id"], check["label"]), "id": check["segment_id"], "reason": "checkin", "date": check["dep_local"],
                             "closes_ts": check["closes_ts"], "link": seg.get("checkin_url", "")})
    trips = [{k: t[k] for k in ("id", "title", "start_date", "end_date", "days_to_go", "preparations_pending")} | {"url": today.ROUTES["trip"] + t["id"]}
             for t in view["ongoing"] + view["upcoming"] if not hand or t["id"] != hand["id"]]
    counts = svc.dashboard()["counts"]
    return {"needs": needs, "coming": coming, "trip": hand, "trips": trips[:6],
            "review": {"parcels": counts.get("mails_review") or 0, "trips": view["needs_review"]["mails"]}}


def offers(svc):
    rows = {}
    for event in svc.store.events(statuses=["confirmed"], unseen=True, limit=30, active_watchers_only=True, current_offers_only=True):
        kind, ident = ("target", event["target_id"]) if event["target_id"] else ("watcher", event["watcher_id"])
        if not ident:
            continue
        row = rows.setdefault((kind, ident), {**today.item(kind, ident, event["title"]), "id": ident, "reason": event["type"], "events": [], "price": event["price"],
                                             "was": event["old_price"], "currency": event["currency"] or "EUR", "shop_url": event["url"], "ts": event["detected_at"],
                                             "said": event["summary"]})
        row["events"].append(event["id"])
    return list(rows.values())


async def board(modules):
    async def side(key, read, empty):
        module = modules.get(key)
        if module is None or module.app is None or module.stopping:
            return {**empty, "state": "off"}
        try:
            return {**await asyncio.to_thread(read, module.app.state.services), "state": "ready"}
        except Exception as exc:                                       # one half failing never hides the other
            return {**empty, "state": "error", "error": f"{type(exc).__name__}: {exc}"[:200]}
    left, right = await asyncio.gather(
        side("shipments", shipments_side, {"needs": [], "coming": [], "trip": None, "trips": [], "review": {"parcels": 0, "trips": 0}}),
        side("products", lambda svc: {"offers": offers(svc)}, {"offers": []}))
    now = datetime.now().astimezone()
    return {"ts": now.timestamp(), "today": date.today().isoformat(), "shipments": left, "products": right,
            "counts": {"needs": len(left["needs"]), "coming": len(left["coming"]), "trips": len(left["trips"]) + bool(left["trip"]), "offers": len(right["offers"])}}


def install(app, modules):
    @app.get("/api/today/board")
    async def read():
        return await board(modules)
