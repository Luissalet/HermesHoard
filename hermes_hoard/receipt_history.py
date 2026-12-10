"""Find recorded deliveries across all shipments, including completed orders."""

import json
from typing import Literal

from pydantic import BaseModel

from .family_delivery import tool
from .purchase_lines import receipt_url
from .purchases import shipment_address
from .shipment_transfers import receipt_transfers
from .today import read_section


View = Literal["all", "open", "confirmed"]


class HistoryQuery(BaseModel):
    query: str = ""
    view: View = "all"
    offset: int = 0
    limit: int = 20
    shipment: str = ""
    receipt: str = ""


TOOL = tool("hermes_receipt_history", "Find recorded deliveries and filter by family transfer status.",
            HistoryQuery, read_only=True)


def rows(svc, query, view):
    records = svc.store.db.query(
        """SELECT s.id, s.label, s.order_ref, delivery.value AS receipt,
                  json_extract(s.extra, '$.purchase_order.origin') AS order_origin
           FROM shipments AS s, json_each(s.extra, '$.purchase_order.receipts') AS delivery
           ORDER BY json_extract(delivery.value, '$.received_at') DESC, s.id, delivery.key DESC"""
    )
    terms = query.casefold().split()
    transfers = receipt_transfers(svc)
    result = []
    for record in records:
        receipt = json.loads(record["receipt"])
        lines = [{"line_id": line["line_id"], "title": line.get("title") or line["line_id"],
                  "quantity": line["quantity"], "unit": line["unit"]} for line in receipt["lines"]]
        label = record["label"] or record["order_ref"]
        searchable = " ".join([label or "", record["order_ref"] or "", *(line["title"] for line in lines)])
        text = searchable.casefold()
        if any(term not in text for term in terms):
            continue
        uri = shipment_address(record["id"])["uri"]
        handoffs = transfers.get((uri, receipt["id"]), [])
        if view == "open" and not any(handoff["status"] != "done" for handoff in handoffs):
            continue
        if view == "confirmed" and not any(handoff["status"] == "done" for handoff in handoffs):
            continue
        origin = json.loads(record["order_origin"]) if record["order_origin"] else None
        if origin and origin["uri"] == uri:
            origin = None
        result.append({"shipment": record["id"], "title": label, "order_ref": record["order_ref"], "order_origin": origin,
                       "receipt": receipt["id"], "received_at": receipt["received_at"], "lines": lines,
                       "adjusted": bool(receipt.get("corrections")), "url": receipt_url(record["id"], receipt["id"]),
                       "transfers": handoffs})
    return result


async def history(modules, args):
    offset = max(args.offset, 0)
    limit = min(100, max(args.limit, 1))
    anchor = None
    if args.receipt:
        def anchor(row):
            return row["receipt"] == args.receipt and (not args.shipment or row["shipment"] == args.shipment)

    result = await read_section(modules, "shipments", lambda svc: rows(svc, args.query, args.view), offset, limit, anchor)
    return {"offset": offset, "limit": limit, **result}


def install(app, modules):
    @app.get("/api/receipts/history")
    async def get(query: str = "", view: View = "all", offset: int = 0, limit: int = 20, shipment: str = "", receipt: str = ""):
        return await history(modules, HistoryQuery(query=query, view=view, offset=offset, limit=limit,
                                                 shipment=shipment, receipt=receipt))
