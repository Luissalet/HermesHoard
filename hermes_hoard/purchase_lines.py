"""Import ordered lines and record each partial delivery against its shipment."""

import json
from datetime import date, datetime, time, timezone
from decimal import Decimal
from urllib.parse import quote

from fastapi import HTTPException
from pydantic import BaseModel, FiniteFloat, Field

from phileas_hoard.model import RETURNED

from . import family_delivery as family
from . import package_plans
from .expenses import lookup
from .purchases import package_record, purchase_line_url, services, shipment_address


class Increment(BaseModel):
    line_id: str
    quantity: FiniteFloat = Field(gt=0)


class QuantityLine(Increment):
    item: family.Ref
    unit: str


class PurchaseLine(QuantityLine):
    title: str | None = None
    quantity: FiniteFloat = Field(ge=0)
    expected_minor: int | None = None


class IncomingPackage(BaseModel):
    tracking_number: str
    lines: list[Increment]
    label: str = ""
    carrier: str = ""


class PurchasePayload(BaseModel):
    lines: list[PurchaseLine] = Field(min_length=1)
    currency: str
    order_ref: str
    packages: list[IncomingPackage] | None = None


Track = family.Envelope[PurchasePayload]


class ShipmentQuery(BaseModel):
    shipment: str


class PackagePlanEdit(ShipmentQuery):
    package: str
    lines: list[Increment]


class PackageReceipt(ShipmentQuery):
    package: str
    request_id: str
    lines: list[Increment] | None = None
    received_on: date | None = Field(None, description="Day it arrived, when it was not today")


class ReceiptPackageEdit(ShipmentQuery):
    receipt: str
    package: str = ""


class ReceiptEdit(ShipmentQuery):
    request_id: str
    lines: list[Increment] = Field(min_length=1)
    received_on: date | None = Field(None, description="Day it arrived, when it was not today")


class RevisedQuantity(BaseModel):
    line_id: str
    quantity: FiniteFloat = Field(ge=0)


class OrderedQuantity(ShipmentQuery, RevisedQuantity):
    pass


class ReceiptCorrection(ShipmentQuery):
    receipt: str
    request_id: str
    lines: list[RevisedQuantity] = Field(min_length=1)


class LineAdd(ShipmentQuery):
    request_id: str
    title: str
    quantity: FiniteFloat = Field(gt=0)
    unit: str
    currency: str = ""


class ProjectEdit(ShipmentQuery):
    project: family.TargetRef


class InventoryItemEdit(ShipmentQuery):
    line_id: str
    item: family.TargetRef


def track(modules, args):
    svc = services(modules, "shipments")
    store = svc.store
    payload = args.payload
    order_key = family.key([args.origin.uri, args.scope.model_dump(), args.project.uri, payload.order_ref, payload.currency.upper()])

    def write():
        existing = store.db.one("SELECT id FROM shipments WHERE json_extract(extra, '$.purchase_order.key') = ?", (order_key,))
        row = store.shipment(existing["id"]) if existing else None
        extra = (row["extra"] or {}) if row else {}
        previous = extra.get("purchase_order") or {}
        lines = {line["line_id"]: line for line in previous.get("lines", [])}
        origin = args.origin.model_dump(mode="json", exclude_none=True)
        order = {"key": order_key, "currency": payload.currency.upper(), "order_ref": payload.order_ref,
                 "origin": origin, "flow_id": args.flow_id,
                 "scope": args.scope.model_dump(exclude_none=True), "project": args.project.model_dump(exclude_none=True),
                 "receipts": previous.get("receipts", [])}
        if previous.get("inventory_items"):
            order["inventory_items"] = previous["inventory_items"]
        if previous.get("quantity_changes"):
            order["quantity_changes"] = previous["quantity_changes"]
        for incoming in payload.lines:
            existing_line = lines.get(incoming.line_id)
            if existing_line is not None and incoming.quantity != existing_line["quantity"]:
                remember_quantity_change(order, incoming.line_id, existing_line["quantity"], incoming.quantity, incoming.unit, origin)
            lines[incoming.line_id] = incoming.model_dump(mode="json", exclude_none=True)
        order["lines"] = list(lines.values())
        new_extra = {**extra, "purchase_order": order}
        if row:
            row = store.update_shipment(row["id"], extra=new_extra)
        else:
            row = store.create_shipment(label=payload.order_ref, order_ref=payload.order_ref,
                                        currency=order["currency"], status="ordered", source="manual", extra=new_extra)
        details = {"order_ref": payload.order_ref}
        if payload.packages:
            details["packages"] = package_plans.import_for_order(store, row, payload.packages)
        return family.done(args.request_id, family.reference(row, "purchase-lines"), **details)

    return family.once(store.db, "track_purchase_lines", args, write)


def receipt_url(shipment, receipt):
    return shipment_address(shipment)["url"] + "&panel=purchase-lines&receipt=" + quote(receipt, safe="")


def quantities(order):
    totals = {}
    for receipt in order["receipts"]:
        for line in receipt["lines"]:
            ident = line["line_id"]
            totals[ident] = totals.get(ident, Decimal(0)) + Decimal(str(line["quantity"]))
    lines = []
    for line in order["lines"]:
        received = totals.get(line["line_id"], Decimal(0))
        difference = Decimal(str(line["quantity"])) - received
        link = order.get("inventory_items", {}).get(line["line_id"])
        lines.append({**line, "received": float(received), "pending": float(max(Decimal(0), difference)),
                      "extra_received": float(max(Decimal(0), -difference)),
                      **({"inventory_item": link} if link else {})})
    return lines


def set_package_plan(modules, args):
    svc = services(modules, "shipments")
    with svc.store.db.transaction() as conn:
        _, order = lookup(modules, args.shipment)
        _, package = lookup(modules, args.package)
        package_plans.replace(conn, order, package, args.lines)
        plans = package_plans.for_order(svc.store, order)
    return {"package_plans": plans}


def receipt_packages(store, shipment):
    rows = store.db.query(
        """SELECT link.receipt_id, package.id, package.label, package.item, package.tracking_number
           FROM shipment_receipt_packages AS link JOIN shipments AS package ON package.id = link.package_id
           WHERE link.shipment_id = ?""", (shipment,),
    )
    return {row["receipt_id"]: package_record(row) for row in rows}


def set_receipt_package(modules, args):
    svc, _ = lookup(modules, args.shipment)
    store = svc.store
    with store.db.transaction() as conn:
        _, current = lookup(modules, args.shipment)
        order = (current["extra"] or {}).get("purchase_order") or {}
        if not any(receipt["id"] == args.receipt for receipt in order.get("receipts", [])):
            raise HTTPException(404, detail="missing_receipt")
        if not args.package:
            conn.execute("DELETE FROM shipment_receipt_packages WHERE shipment_id = ? AND receipt_id = ?",
                         (args.shipment, args.receipt))
            return {"receipt": args.receipt, "package": None}
        _, package = lookup(modules, args.package)
        conn.execute(
            """INSERT INTO shipment_receipt_packages(shipment_id, receipt_id, package_id) VALUES (?, ?, ?)
               ON CONFLICT(shipment_id, receipt_id) DO UPDATE SET package_id = excluded.package_id""",
            (args.shipment, args.receipt, args.package),
        )
        return {"receipt": args.receipt, "package": package_record(package)}


def receipt_quantities(receipt):
    return [{"line_id": line["line_id"], "title": line.get("title") or line["line_id"],
             "quantity": line["quantity"], "unit": line["unit"]} for line in receipt["lines"]]


def package_receipts(modules, args):
    svc, _ = lookup(modules, args.shipment)
    rows = svc.store.db.query(
        """SELECT orders.id, orders.label, orders.order_ref, entries.value AS receipt,
                  COALESCE(NULLIF(json_extract(orders.extra, '$.purchase_order.currency'), ''),
                           NULLIF(orders.currency, ''), 'EUR') AS currency
           FROM shipment_receipt_packages AS link JOIN shipments AS orders ON orders.id = link.shipment_id
           JOIN json_each(orders.extra, '$.purchase_order.receipts') AS entries
             ON json_extract(entries.value, '$.id') = link.receipt_id
           WHERE link.package_id = ? ORDER BY json_extract(entries.value, '$.received_at') DESC, orders.id""", (args.shipment,),
    )
    items = []
    for row in rows:
        receipt = json.loads(row["receipt"])
        handoffs = receipt.get("handoffs", {})
        inventory = [handoff["result"] for handoff in handoffs.values()
                     if handoff["operation"] == "receive_delivery_lines" and handoff.get("result")]
        ledger = {key: handoff for key, handoff in handoffs.items()
                  if handoff["operation"] == "reconcile_purchase" and handoff.get("result")}
        lines = [{**line, "url": purchase_line_url(row["id"], line["line_id"])} for line in receipt_quantities(receipt)]
        items.append({"title": row["label"] or row["order_ref"], "shipment": row["id"], "receipt": receipt["id"],
                      "received_at": receipt["received_at"], "url": receipt_url(row["id"], receipt["id"]),
                      "lines": lines, "inventory": inventory,
                      "currency": row["currency"], "ledger": ledger})
    return {"items": items, "plans": package_plans.for_package(svc.store, args.shipment)}


def view(row, packages):
    order = (row.get("extra") or {}).get("purchase_order")
    if not order:
        return None
    receipts = [{**receipt, "url": receipt_url(row["id"], receipt["id"]),
                 **({"package": packages[receipt["id"]]} if receipt["id"] in packages else {})}
                for receipt in order["receipts"]]
    return {**order, "lines": quantities(order), "receipts": receipts}


def active_order_quantities(store):
    rows = store.db.query(
        """SELECT id, label, order_ref, extra FROM shipments
        WHERE json_extract(extra, '$.purchase_order.key') IS NOT NULL
          AND archived = 0 AND history_only = 0 AND status != ?
        ORDER BY updated_ts DESC, id""", (RETURNED,),
    )
    return [(row["id"], row["label"] or row["order_ref"], quantities(json.loads(row["extra"])["purchase_order"]))
            for row in rows]


def arrival(day):
    """The moment kept for a delivery: now, or noon of the day it is said to have arrived."""
    now = datetime.now().astimezone()
    if day is None or day == now.date():
        return now.astimezone(timezone.utc).isoformat()
    if day > now.date():
        raise HTTPException(422, detail="future_delivery_date")
    return datetime.combine(day, time(12)).astimezone().isoformat()


def record_receipt(store, row, request_id, ordered_lines, package=None, received_on=None):
    extra = row.get("extra") or {}
    order = extra.get("purchase_order")
    known = {line["line_id"]: line for line in order["lines"]} if order else {}
    if any(line.line_id not in known for line in ordered_lines):
        return family.failed(request_id, "missing_purchase_line")
    lines = [{**known[line.line_id], "quantity": line.quantity} for line in ordered_lines]
    for line in lines:
        line.pop("expected_minor", None)
    receipt = {"id": request_id, "received_at": arrival(received_on), "lines": lines}
    order["receipts"].append(receipt)
    row = store.update_shipment(row["id"], extra=extra)
    result = {**receipt, "url": receipt_url(row["id"], request_id)}
    if package is not None:
        store.db.execute("INSERT INTO shipment_receipt_packages(shipment_id, receipt_id, package_id) VALUES (?, ?, ?)",
                         (row["id"], request_id, package["id"]))
        result["package"] = package_record(package)
    return family.done(request_id, family.reference(row, "receipt:" + request_id), receipt=result)


def receive(modules, args):
    svc, _ = lookup(modules, args.shipment)
    store = svc.store

    def write():
        return record_receipt(store, store.shipment(args.shipment), args.request_id, args.lines, received_on=args.received_on)

    return family.once(store.db, "shipment_receive_lines", args, write)


def receive_package_plan(modules, args):
    svc = services(modules, "shipments")
    store = svc.store

    def write():
        _, order = lookup(modules, args.shipment)
        _, package = lookup(modules, args.package)
        if args.lines:
            return record_receipt(store, order, args.request_id, args.lines, package, args.received_on)
        if args.lines is not None:
            return family.failed(args.request_id, "missing_received_quantities")
        plans = package_plans.for_order(store, order, package["id"])
        pending = [Increment(line_id=line["line_id"], quantity=line["remaining"])
                   for plan in plans for line in plan["lines"] if line["remaining"] > 0]
        if not pending:
            return family.failed(args.request_id, "no_pending_package_lines")
        return record_receipt(store, order, args.request_id, pending, package, args.received_on)

    return family.once(store.db, "shipment_receive_package_plan", args, write)


def correct(modules, args):
    svc, _ = lookup(modules, args.shipment)
    store = svc.store

    def write():
        row = store.shipment(args.shipment)
        extra = row.get("extra") or {}
        order = extra.get("purchase_order") or {}
        receipt = next((entry for entry in order.get("receipts", []) if entry["id"] == args.receipt), None)
        if receipt is None:
            return family.failed(args.request_id, "missing_receipt")

        known = {}
        for line in receipt["lines"]:
            ident = line["line_id"]
            total = Decimal(str(known.get(ident, {}).get("quantity", 0))) + Decimal(str(line["quantity"]))
            known[ident] = {**line, "quantity": float(total)}
        updates = {line.line_id: line.quantity for line in args.lines}
        if not updates.keys() <= known.keys():
            return family.failed(args.request_id, "missing_purchase_line")
        before = list(known.values())
        after = [{**line, "quantity": updates.get(ident, line["quantity"])} for ident, line in known.items()]
        if before != after:
            timestamp = datetime.now(timezone.utc).isoformat()
            receipt.setdefault("corrections", []).append({"request_id": args.request_id, "at": timestamp, "previous": before})
            receipt["lines"] = after
            receipt["revision"] = "correction:" + args.request_id
            row = store.update_shipment(row["id"], extra=extra)
        result = family.reference(row, "receipt:" + receipt["id"])
        registered = family.status(store.db, receipt["id"])
        result["revision"] = receipt.get("revision") or registered.get("result", {}).get("revision") or result["revision"]
        return family.done(args.request_id, result, receipt={**receipt, "url": receipt_url(row["id"], receipt["id"])})

    return family.once(store.db, "shipment_correct_receipt", args, write)


def remember_quantity_change(order, line_id, before, after, unit, source=None):
    change = {"at": datetime.now(timezone.utc).isoformat(), "before": before, "after": after, "unit": unit}
    if source is not None:
        change["source"] = source
    order.setdefault("quantity_changes", {}).setdefault(line_id, []).append(change)


def set_ordered_quantity(modules, args):
    svc = services(modules, "shipments")
    with svc.store.db.transaction():
        _, shipment = lookup(modules, args.shipment)
        extra = shipment.get("extra") or {}
        order = extra.get("purchase_order") or {}
        line = next((candidate for candidate in order.get("lines", []) if candidate["line_id"] == args.line_id), None)
        if line is None:
            raise HTTPException(404, detail="missing_purchase_line")
        if line["quantity"] != args.quantity:
            remember_quantity_change(order, args.line_id, line["quantity"], args.quantity, line["unit"])
            line["quantity"] = args.quantity
            shipment = svc.store.update_shipment(args.shipment, extra=extra)
        return {"quantity": line["quantity"], "reference": family.reference(shipment, "line:" + args.line_id)}


def add_line_activity(order, shipment):
    activity = {line["line_id"]: {"packages": [], "receipts": []} for line in order["lines"]}
    for plan in order["package_plans"]:
        for line in plan["lines"]:
            activity[line["line_id"]]["packages"].append({
                "package": plan["package"], "quantity": line["quantity"],
                "received": line["received"], "remaining": line["remaining"],
            })
    for receipt in reversed(order["receipts"]):
        for line in receipt["lines"]:
            if line["line_id"] in activity:
                activity[line["line_id"]]["receipts"].append({
                    "id": receipt["id"], "received_at": receipt["received_at"], "url": receipt["url"],
                    "quantity": line["quantity"], "unit": line["unit"], "package": receipt.get("package"),
                })
    for line in order["lines"]:
        line_id = line["line_id"]
        line["activity"] = {**activity[line_id], "changes": order.get("quantity_changes", {}).get(line_id, [])}
        line["reference"] = family.reference(shipment, "line:" + line_id)
        line["url"] = purchase_line_url(shipment["id"], line_id)


def get(modules, args):
    svc, row = lookup(modules, args.shipment)
    packages = receipt_packages(svc.store, args.shipment)
    order = view(row, packages)
    if order:
        order["package_plans"] = package_plans.for_order(svc.store, row)
        order["package_allocation"] = package_plans.allocation(order["lines"], order["package_plans"])
        add_line_activity(order, row)
    return {"order": order, "currency": row.get("currency") or "EUR"}


def add_line(modules, args):
    svc, _ = lookup(modules, args.shipment)
    store = svc.store

    def write():
        row = store.shipment(args.shipment)
        extra = row.get("extra") or {}
        origin = family.reference(row, "purchase-lines")
        previous = (extra.get("pickup_agenda") or {}).get("context") or {}
        order = extra.get("purchase_order") or {
            "key": family.key(["local", row["id"]]), "order_ref": row["order_ref"],
            "currency": (args.currency.strip() or row.get("currency") or "EUR").upper(),
            "origin": origin, "flow_id": previous.get("flow_id") or "purchase:" + row["id"],
            "scope": previous.get("scope") or {"sphere": "personal"}, "project": previous.get("project"),
            "lines": [], "receipts": [],
        }
        ident = "local-" + family.key([row["id"], args.request_id])[:20]
        item = {"uri": origin["uri"], "locator": "line:" + ident, "revision": ident}
        line = {"line_id": ident, "title": args.title.strip(), "quantity": args.quantity,
                "unit": args.unit.strip(), "item": item}
        order["lines"].append(line)
        row = store.update_shipment(row["id"], extra={**extra, "purchase_order": order})
        return family.done(args.request_id, family.reference(row, item["locator"]), line=line)

    return family.once(store.db, "shipment_purchase_line_add", args, write)


async def set_project(modules, args):
    svc, row = lookup(modules, args.shipment)
    order = (row["extra"] or {}).get("purchase_order")
    if not order:
        raise HTTPException(404, detail="missing_purchase_order")
    project = await family.resolve(args.project, order["scope"])
    if not project:
        raise HTTPException(422, detail="missing_project_revision")
    svc.store.db.execute("UPDATE shipments SET extra = json_set(extra, '$.purchase_order.project', json(?)) WHERE id = ?",
                         (json.dumps(project, ensure_ascii=False), row["id"]))
    return {"project": project}


async def set_inventory_item(modules, args):
    svc, row = lookup(modules, args.shipment)
    order = (row["extra"] or {}).get("purchase_order")
    if not order:
        raise HTTPException(404, detail="missing_purchase_order")
    item = await family.resolve(args.item, order["scope"])
    if not item:
        raise HTTPException(422, detail="missing_item_revision")
    store = svc.store
    with store.db.transaction():
        extra = store.shipment(row["id"])["extra"]
        current = extra.get("purchase_order") or {}
        if not any(line["line_id"] == args.line_id for line in current.get("lines", [])):
            raise HTTPException(404, detail="missing_purchase_line")
        current.setdefault("inventory_items", {})[args.line_id] = item
        store.update_shipment(row["id"], extra=extra)
    return {"line_id": args.line_id, "inventory_item": item}


def delivery_get(modules, args):
    svc = services(modules, "shipments")
    return family.status(svc.store.db, args.request_id)


OPERATIONS = {
    "track_purchase_lines": (Track, track, "Track ordered lines and their optional package allocations, returning their family references."),
    "shipment_purchase_lines": (ShipmentQuery, get, "Read ordered, received and pending quantities and the expected packages and recorded deliveries for each line."),
    "shipment_purchase_line_add": (LineAdd, add_line, "Add a local purchase line to an existing shipment."),
    "shipment_purchase_quantity_set": (OrderedQuantity, set_ordered_quantity, "Change the ordered quantity of a line while keeping its receipts and package plans."),
    "shipment_receive_lines": (ReceiptEdit, receive, "Record a partial shipment receipt against its purchase lines, today or on the day it arrived."),
    "shipment_correct_receipt": (ReceiptCorrection, correct, "Correct recorded quantities on an existing receipt in Hermes."),
    "shipment_receive_package_plan": (PackageReceipt, receive_package_plan, "Record expected or explicitly received quantities of a package as a linked receipt."),
    "shipment_package_plan_set": (PackagePlanEdit, set_package_plan, "Set the expected order quantities for a tracked package."),
    "shipment_receipt_package_set": (ReceiptPackageEdit, set_receipt_package, "Link or unlink a recorded receipt from its carrier shipment."),
    "shipment_package_receipts": (ShipmentQuery, package_receipts, "List the receipts delivered by a carrier shipment."),
    "family_delivery_get": (family.DeliveryQuery, delivery_get, "Recover a confirmed family delivery by request ID."),
}
TOOLS = [family.tool(name, description, schema, run in (get, delivery_get, package_receipts))
         for name, (schema, run, description) in OPERATIONS.items()]
PROJECT_TOOL = family.tool("shipment_purchase_project_set", "Link a shipment's purchase lines to an Atlas project.", ProjectEdit)
ITEM_TOOL = family.tool("shipment_purchase_item_set", "Link a purchase line to its inventory or pantry item.", InventoryItemEdit)
TOOLS.extend((PROJECT_TOOL, ITEM_TOOL))


def call(modules, name, args):
    schema, run, _ = OPERATIONS[name]
    return run(modules, schema.model_validate(args))


def install(app, modules):
    @app.get("/api/shipment-purchase-lines")
    async def quantities(shipment: str):
        return get(modules, ShipmentQuery(shipment=shipment))

    @app.post("/api/shipment-purchase-lines")
    async def import_order(args: Track):
        return track(modules, args)

    @app.post("/api/shipment-purchase-receipts")
    async def record(args: ReceiptEdit):
        return receive(modules, args)

    @app.post("/api/shipment-purchase-receipts/correction")
    async def amend(args: ReceiptCorrection):
        return correct(modules, args)

    @app.post("/api/shipment-purchase-line")
    async def add(args: LineAdd):
        return add_line(modules, args)

    @app.post("/api/shipment-purchase-quantity")
    async def set_quantity(args: OrderedQuantity):
        return set_ordered_quantity(modules, args)

    @app.post("/api/shipment-package-plans")
    async def plan_package(args: PackagePlanEdit):
        return set_package_plan(modules, args)

    @app.post("/api/shipment-package-plans/receive")
    async def receive_plan(args: PackageReceipt):
        return receive_package_plan(modules, args)

    @app.get("/api/shipment-receipt-packages")
    async def receipts_for_package(shipment: str):
        return package_receipts(modules, ShipmentQuery(shipment=shipment))

    @app.post("/api/shipment-receipt-packages")
    async def link_package(args: ReceiptPackageEdit):
        return set_receipt_package(modules, args)

    @app.post("/api/shipment-purchase-project")
    async def project(args: ProjectEdit):
        return await set_project(modules, args)

    @app.post("/api/shipment-purchase-item")
    async def inventory_item(args: InventoryItemEdit):
        return await set_inventory_item(modules, args)

    @app.get("/api/family-deliveries/{request_id}")
    async def recovery(request_id: str):
        return delivery_get(modules, family.DeliveryQuery(request_id=request_id))
