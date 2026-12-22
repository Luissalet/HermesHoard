"""Short, independent views of the work that is due in Hermes."""
import asyncio
from datetime import date, timedelta
from decimal import Decimal
from urllib.parse import quote

from fastapi import HTTPException
from pydantic import BaseModel

from phileas_hoard.action import action_required, sort_key as action_sort_key
from phileas_hoard.model import DELIVERED, OUT_FOR_DELIVERY
from phileas_hoard.travel.notices import label as segment_label

from .package_plans import for_package
from .purchase_lines import active_order_quantities
from .purchases import purchase_line_url
from .family_delivery import tool

TOOL = {
    "name": "hermes_today",
    "description": "See parcels, outstanding or surplus order quantities, travel preparations, departure reminders and product alerts.",
    "inputSchema": {"type": "object", "properties": {}},
    "annotations": {"readOnlyHint": True},
}


class ReceiptPage(BaseModel):
    offset: int = 0
    limit: int = 20
    shipment: str = ""


PENDING_TOOL = tool("hermes_pending_receipts", "List shipments with order lines still to receive.",
                    ReceiptPage, read_only=True)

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


def receipt_rows(orders, covered=None):
    pending = []
    for ident, title, lines in orders:
        lines = [line for line in lines if line["pending"] > 0]
        if covered and ident in covered:
            quantities = covered[ident]
            remaining = [(line, Decimal(str(line["pending"])) - quantities.get(line["line_id"], 0)) for line in lines]
            lines = [{**line, "pending": float(amount)} for line, amount in remaining if amount > 0]
        if not lines:
            continue
        row = item("shipment", ident, title, reason="purchase_receipt", pending=len(lines), shipment=ident)
        row["url"] += "&panel=purchase-lines"
        row["lines"] = [
            {"line_id": line["line_id"], "title": line.get("title") or line["line_id"],
             "quantity": line["pending"], "unit": line["unit"], "url": row["url"] + "&line=" + quote(line["line_id"], safe="")}
            for line in lines
        ]
        if len(lines) == 1:
            row.update({"quantity": lines[0]["pending"], "unit": lines[0]["unit"]})
        pending.append((ident, row))
    return pending


def surplus_rows(orders):
    result = []
    for ident, title, lines in orders:
        for line in lines:
            if line["extra_received"] > 0:
                row = item("shipment", ident, title, reason="purchase_surplus", shipment=ident, unit=line["unit"],
                           line_title=line.get("title") or line["line_id"], quantity=line["extra_received"],
                           locator="line:" + line["line_id"])
                row["url"] = purchase_line_url(ident, line["line_id"])
                result.append(row)
    return result


def delivered_receipts(svc):
    packages = svc.store.db.query(
        """SELECT id, label, item, tracking_number FROM shipments AS package
           WHERE archived = 0 AND history_only = 0 AND status = ?
             AND EXISTS (SELECT 1 FROM shipment_package_plans WHERE package_id = package.id)
           ORDER BY COALESCE(delivered_ts, updated_ts) DESC, id""", (DELIVERED,),
    )
    items, covered = [], {}
    for package in packages:
        lines = []
        for plan in for_package(svc.store, package["id"]):
            pending = [line for line in plan["lines"] if line["remaining"] > 0]
            lines.extend(pending)
            if pending:
                quantities = covered.setdefault(plan["order"]["shipment"], {})
                for line in pending:
                    ident = line["line_id"]
                    quantities[ident] = quantities.get(ident, Decimal(0)) + Decimal(str(line["remaining"]))
        if not lines:
            continue
        label = package["label"] or package["item"] or package["tracking_number"]
        row = item("shipment", package["id"], label, reason="package_receipt", pending=len(lines), shipment=package["id"])
        row["url"] += "&panel=package-plans"
        if len(lines) == 1:
            row.update(quantity=lines[0]["remaining"], unit=lines[0]["unit"])
        items.append(row)
    return items, covered


def shipments(svc):
    today = date.fromtimestamp(svc.clock())
    arrivals, actions = [], []
    delivered, covered = delivered_receipts(svc)
    orders = active_order_quantities(svc.store)
    pending = dict(receipt_rows(orders, covered))
    for row in svc.store.shipments(active=True, limit=300):
        action = action_required(row, today)
        label = row["label"] or row["item"] or row["merchant"]
        if action:
            actions.append(item("shipment", row["id"], label, action=action, date=action["deadline"]))
        elif row["id"] not in pending and row["id"] not in covered and (
            row["status"] == OUT_FOR_DELIVERY or (row["eta_likely"] == today.isoformat() and not (row.get("extra") or {}).get("late")
                                                  and (row["eta_to"] or "") <= (today + timedelta(days=1)).isoformat())
        ):          # the estimate of a late parcel is always «today», and one of three weeks says nothing of today
            arrivals.append(item("shipment", row["id"], label, reason="arrival", date=row["eta_likely"]))
    actions.sort(key=action_sort_key)
    for row in actions:
        row["reason"] = row.pop("action")["kind"]
    return actions + delivered + surplus_rows(orders) + list(pending.values()) + arrivals


def departure_reminders(svc):
    now = svc.clock()
    day_seconds = 24 * 60 * 60
    segments = svc.tstore.db.query(
        """
        SELECT s.*, json_extract(s.extra, '$.departure_plan.start') AS departure_start,
               unixepoch(json_extract(s.extra, '$.departure_plan.start')) AS departure_epoch
        FROM segments s
        LEFT JOIN trips t ON t.id = s.trip_id
        WHERE json_extract(s.extra, '$.departure_plan.state') = 'planned'
          AND s.status != 'cancelled' AND s.history_only = 0
          AND coalesce(t.cancelled, 0) = 0 AND coalesce(t.history_only, 0) = 0
          AND unixepoch(json_extract(s.extra, '$.departure_plan.start')) BETWEEN ? AND ?
        ORDER BY departure_epoch, s.id
        """,
        (now - day_seconds, now + day_seconds),
    )
    lang = svc.travel.cfg().lang
    reminders = []
    for segment in segments:
        reminder = item("segment", segment["id"], segment_label(dict(segment), lang), reason="departure_plan",
                        starts_at=segment["departure_start"], overdue=segment["departure_epoch"] < now,
                        locator="departure-plan")
        reminder["url"] += "&panel=departure-plan"
        reminders.append(reminder)
    return reminders


def travel(svc):
    view = svc.travel.overview(all_upcoming=True)
    checkins = [item("segment", s["segment_id"], s["label"], reason="checkin", date=s["dep_local"])
                for s in view["checkins"] if s["state"] in ("open", "unknown_open")]
    trips = sorted(view["ongoing"] + view["upcoming"], key=lambda trip: trip["preparations_due"] or "9999")
    rows = []
    for trip in trips:
        pending = trip["preparations_pending"]
        if not (pending or trip in view["ongoing"] or trip == view["next_trip"]):
            continue
        row = item("trip", trip["id"], trip["title"], reason="preparations" if pending else "trip",
                   date=trip["preparations_due"] or trip["start_date"], pending=pending, overdue=trip["preparations_overdue"])
        if pending:
            row["url"] += "&panel=preparations"
            if task := trip.get("preparations_next_task"):
                row["url"] += "&preparation=" + quote(task, safe="")
                row["preparation"] = trip["preparations_next_title"]
        rows.append(row)
    return departure_reminders(svc) + checkins + rows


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


async def read_section(modules, module_key, read, offset=0, limit=4, anchor=None):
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
    if anchor is not None:
        index = next((index for index, row in enumerate(rows) if anchor(row)), None)
        if index is not None:
            offset = (index // limit) * limit
        elif rows:
            offset = min(offset, ((len(rows) - 1) // limit) * limit)
        else:
            offset = 0
    result = {"state": "ready", "items": rows[offset:offset + limit], "count": len(rows)}
    return {**result, "offset": offset} if anchor is not None else result


async def section(modules, key):
    module_key, read = SECTIONS[key]
    return await read_section(modules, module_key, read)


def pending_receipts(svc):
    return [row for _, row in receipt_rows(active_order_quantities(svc.store))]


async def receipt_page(modules, args):
    offset = max(args.offset, 0)
    limit = min(100, max(args.limit, 1))
    anchor = (lambda row: row["shipment"] == args.shipment) if args.shipment else None
    page = await read_section(modules, "shipments", pending_receipts, offset, limit, anchor)
    return {"offset": offset, "limit": limit, **page}


async def all_sections(modules):
    return dict(zip(SECTIONS, await asyncio.gather(*(section(modules, key) for key in SECTIONS))))


def install(app, modules):
    @app.get("/api/pending-receipts")
    async def receipts(offset: int = 0, limit: int = 20, shipment: str = ""):
        return await receipt_page(modules, ReceiptPage(offset=offset, limit=limit, shipment=shipment))

    @app.get("/api/today")
    async def today():
        return await all_sections(modules)

    @app.get("/api/today/{key}")
    async def part(key: str):
        if key not in SECTIONS:
            raise HTTPException(404, detail="unknown_section")
        return await section(modules, key)
