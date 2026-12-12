"""Read-only delivery board shared by the product browser and the assistant."""
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field

from .action import action_required, fold, sort_key
from .carriers.tz import madrid
from .model import AVAILABLE_FOR_PICKUP, FINAL, OUT_FOR_DELIVERY, label
from .numbers import carrier_name


class BoardArgs(BaseModel):
    section: Literal["active", "attention", "today", "past", "all"] = "active"
    query: str = Field("", max_length=100)
    offset: int = Field(0, ge=0)
    limit: int = Field(10, ge=1, le=40)
    shipment_id: str = Field("", max_length=80, description="Select a route on this page. Defaults to the first parcel.")


def _visible(value, shipment):
    # Manual imports can use the tracking number as a label. Mail can embed the
    # order reference in a longer label with spaces, separators or a store prefix.
    def compact(text):
        return "".join(c for c in fold(text) if c.isalnum())

    text = compact(value)
    for field in ("tracking_number", "order_ref"):
        ref = compact(shipment[field])
        if ref and ref in text:
            return ""
    return value


def _route(svc, shipment, lang):
    # The latest scans are facts, not a predicted route or a live GPS position.
    sid = shipment["id"]
    events = svc.store.events(sid, limit=9)
    return dict(shipment_id=sid, more=len(events) > 8, stops=[
        dict(ts=e["ts"], location=_visible(e["location"], shipment), status=e["status"], status_label=label(e["status"], lang),
             source=e["source"]) for e in events[:8]])


def board(svc, args):
    today = datetime.fromtimestamp(svc.clock(), madrid()).date()
    lang = svc.setting("ui.language")
    words = fold(args.query).split()
    counts = dict(active=0, attention=0, today=0, past=0, all=0)
    rows = []
    # Keep search local. Neither tracking numbers nor order references are returned.
    for raw in svc.store.db.query("""SELECT id,label,item,merchant,carrier,tracking_number,order_ref,status,
            status_text,status_ts,last_location,eta_from,eta_to,eta_likely,pickup_deadline,delivered_ts,
            delivered_assumed,archived,history_only,created_ts,last_change_ts,fail_count,
            json_extract(extra,'$.late') late, json_extract(extra,'$.received_ts') received
            FROM shipments"""):
        s = dict(raw)
        carrier = carrier_name(s["carrier"])
        haystack = fold(" ".join([carrier, *(s[k] for k in (
            "label", "item", "merchant", "tracking_number", "order_ref", "last_location", "carrier"))]))
        if not all(word in haystack for word in words):
            continue
        past = bool(s["archived"] or s["history_only"] or s["received"] or s["status"] in FINAL)
        action = None if past else action_required(s, today)
        late = bool(not past and s["late"])
        stalled = not past and s["fail_count"] >= 3
        dispatch_today = (s["status"] == OUT_FOR_DELIVERY and
                          datetime.fromtimestamp(s["status_ts"] or s["created_ts"], madrid()).date() == today)
        due = not past and (dispatch_today or (
            s["eta_likely"] == today.isoformat() and not action and not late))
        tags = dict(active=not past, attention=bool(action or late or stalled), today=due, past=past, all=True)
        for key in counts:
            counts[key] += int(tags[key])
        if not tags[args.section]:
            continue
        info = {k: action[k] for k in ("kind", "urgent", "deadline", "days_left")} if action else None
        updated = s["last_change_ts"] or s["status_ts"] or s["created_ts"]
        eta = None
        if not past and s["status"] != AVAILABLE_FOR_PICKUP and (s["eta_likely"] or s["eta_from"] or s["eta_to"]):
            eta = dict(likely=s["eta_likely"], start=s["eta_from"], end=s["eta_to"])
        merchant = _visible(s["merchant"], s)
        title = _visible(s["label"], s) or _visible(s["item"], s) or merchant or ("Envío" if lang == "es" else "Shipment")
        row = dict(id=s["id"], title=title,
                   merchant=merchant, carrier=carrier, status=s["status"], status_label=label(s["status"], lang),
                   action=info, late=late, stalled=stalled, due=due, past=past, eta=eta, updated=updated,
                   location=_visible(s["last_location"], s), delivered=s["delivered_ts"], assumed=bool(s["delivered_assumed"]))
        priority = (past, not tags["attention"], sort_key(row), not due,
                    s["eta_likely"] if not past and s["eta_likely"] else "9999", -updated, s["id"])
        rows.append((priority, row, s))
    rows.sort(key=lambda pair: pair[0])
    page = rows[args.offset:args.offset + args.limit]
    items = [r for _, r, _ in page]
    selected = next((s for _, _, s in page if s["id"] == args.shipment_id), page[0][2] if page else None)
    return dict(counts=counts, items=items, total=len(rows), today=today.isoformat(),
                route=_route(svc, selected, lang) if selected else None)
