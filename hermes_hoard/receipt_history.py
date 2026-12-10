"""Find recorded deliveries across all shipments, including completed orders."""

import json
from typing import Literal

from pydantic import BaseModel

from .family_delivery import tool
from .purchase_lines import receipt_quantities, receipt_url
from .purchases import package_record, shipment_address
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
    package: str = ""


TOOL = tool("hermes_receipt_history", "Find recorded deliveries by order, item or tracking number and filter by package or transfer status.",
            HistoryQuery, read_only=True)


def rows(svc, query, view, package_id):
    records = svc.store.db.query(
        """SELECT s.id, s.label, s.order_ref, s.tracking_number AS shipment_number, delivery.value AS receipt,
                  json_extract(s.extra, '$.purchase_order.origin') AS order_origin,
                  package.id AS package_id, package.label AS package_label,
                  package.item AS package_item, package.tracking_number AS package_number
           FROM shipments AS s CROSS JOIN json_each(s.extra, '$.purchase_order.receipts') AS delivery
           LEFT JOIN shipment_receipt_packages AS link
             ON link.shipment_id = s.id AND link.receipt_id = json_extract(delivery.value, '$.id')
           LEFT JOIN shipments AS package ON package.id = link.package_id
           WHERE (? = '' OR link.package_id = ?)
           ORDER BY json_extract(delivery.value, '$.received_at') DESC, s.id, delivery.key DESC""",
        (package_id, package_id),
    )
    terms = query.casefold().split()
    transfers = receipt_transfers(svc)
    result = []
    for record in records:
        receipt = json.loads(record["receipt"])
        lines = receipt_quantities(receipt)
        label = record["label"] or record["order_ref"]
        package = None
        if record["package_id"]:
            package = package_record({"id": record["package_id"], "label": record["package_label"],
                                      "item": record["package_item"], "tracking_number": record["package_number"]})
        package_title = package["title"] if package else ""
        searchable = " ".join([label or "", record["order_ref"] or "", *(line["title"] for line in lines),
                               package_title, record["package_number"] or "", record["shipment_number"] or ""])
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
                       "transfers": handoffs, "package": package,
                       "tracking_number": (package or {}).get("tracking_number") or record["shipment_number"]})
    return result


async def history(modules, args):
    offset = max(args.offset, 0)
    limit = min(100, max(args.limit, 1))
    anchor = None
    if args.receipt:
        def anchor(row):
            return row["receipt"] == args.receipt and (not args.shipment or row["shipment"] == args.shipment)

    result = await read_section(modules, "shipments", lambda svc: rows(svc, args.query, args.view, args.package), offset, limit, anchor)
    return {"offset": offset, "limit": limit, **result}


def install(app, modules):
    @app.get("/api/receipts/history")
    async def get(query: str = "", view: View = "all", offset: int = 0, limit: int = 20,
                  shipment: str = "", receipt: str = "", package: str = ""):
        return await history(modules, HistoryQuery(query=query, view=view, offset=offset, limit=limit,
                                                 shipment=shipment, receipt=receipt, package=package))
