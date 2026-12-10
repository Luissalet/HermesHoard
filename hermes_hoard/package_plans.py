"""Expected purchase quantities per parcel, independently of recorded receipts."""

from collections import defaultdict
from decimal import Decimal

from fastapi import HTTPException

from phileas_hoard import numbers

from .family_delivery import reference
from .purchases import package_record, purchase_line_url, shipment_address


def replace(conn, shipment, package, lines):
    order = (shipment["extra"] or {}).get("purchase_order") or {}
    known = {line["line_id"] for line in order.get("lines", [])}
    quantities = {line.line_id: line.quantity for line in lines}
    if not quantities.keys() <= known:
        raise HTTPException(422, detail="missing_purchase_line")
    keys = (shipment["id"], package["id"])
    conn.execute("DELETE FROM shipment_package_plans WHERE shipment_id = ? AND package_id = ?", keys)
    conn.executemany(
        "INSERT INTO shipment_package_plans(shipment_id, package_id, line_id, quantity) VALUES (?, ?, ?, ?)",
        [(*keys, line_id, quantity) for line_id, quantity in quantities.items()],
    )


def import_for_order(store, shipment, packages):
    per_number = {}
    for package in packages:
        number = numbers.normalize(package.tracking_number)
        if not number:
            raise HTTPException(422, detail="missing_package_tracking")
        _, lines = per_number.setdefault(number, (package, {}))
        lines.update({line.line_id: line for line in package.lines})

    results = []
    for number, (metadata, lines) in per_number.items():
        package = store.by_number(number)
        if package is None:
            package = store.create_shipment(label=metadata.label or number, tracking_number=number,
                                            carrier=metadata.carrier, status="ordered", source="manual")
        replace(store.db, shipment, package, lines.values())
        results.append({**reference(package, None), "tracking_number": number})
    return results


def for_order(store, shipment, package_id=None):
    rows = store.db.query(
        """SELECT pkg.id, pkg.label, pkg.item, pkg.tracking_number, plan.line_id, plan.quantity
           FROM shipment_package_plans AS plan JOIN shipments AS pkg ON pkg.id = plan.package_id
           WHERE plan.shipment_id = ? AND (? IS NULL OR plan.package_id = ?)
           ORDER BY pkg.label, pkg.id, plan.line_id""",
        (shipment["id"], package_id, package_id),
    )
    if not rows:
        return []
    order = (shipment["extra"] or {})["purchase_order"]
    lines = {line["line_id"]: line for line in order["lines"]}
    links = store.db.query("SELECT receipt_id, package_id FROM shipment_receipt_packages WHERE shipment_id = ?",
                           (shipment["id"],))
    packages = {link["receipt_id"]: link["package_id"] for link in links}
    received = defaultdict(Decimal)
    for receipt in order["receipts"]:
        for line in receipt["lines"]:
            received[(packages.get(receipt["id"]), line["line_id"])] += Decimal(str(line["quantity"]))
    plans = {}
    for row in rows:
        if row["line_id"] not in lines:
            continue
        plan = plans.setdefault(row["id"], {"package": package_record(row), "lines": []})
        line = lines[row["line_id"]]
        arrived = received[(row["id"], row["line_id"])]
        expected = Decimal(str(row["quantity"]))
        plan["lines"].append({"line_id": row["line_id"], "title": line.get("title") or row["line_id"], "unit": line["unit"],
                              "quantity": float(expected), "received": float(arrived),
                              "remaining": float(max(Decimal(0), expected - arrived))})
    return list(plans.values())


def allocation(lines, plans):
    planned = defaultdict(Decimal)
    for plan in plans:
        for line in plan["lines"]:
            planned[line["line_id"]] += Decimal(str(line["remaining"]))
    summary = []
    for line in lines:
        ident = line["line_id"]
        remaining = Decimal(str(line["pending"]))
        expected = planned[ident]
        summary.append({"line_id": ident, "title": line.get("title") or ident, "unit": line["unit"],
                        "planned": float(expected), "unallocated": float(max(Decimal(0), remaining - expected)),
                        "overplanned": float(max(Decimal(0), expected - remaining))})
    return summary


def for_package(store, package):
    rows = store.db.query("SELECT DISTINCT shipment_id FROM shipment_package_plans WHERE package_id = ? ORDER BY shipment_id",
                          (package,))
    plans = []
    for row in rows:
        shipment = store.shipment(row["shipment_id"])
        order = {"shipment": shipment["id"], "title": shipment["label"] or shipment["order_ref"],
                 "url": shipment_address(shipment["id"])["url"] + "&panel=purchase-lines"}
        for plan in for_order(store, shipment, package):
            for line in plan["lines"]:
                line["url"] = purchase_line_url(shipment["id"], line["line_id"])
            plans.append({**plan, "order": order})
    return plans
