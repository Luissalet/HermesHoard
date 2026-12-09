"""Record a shipment's expense through the family's ledger service."""
import asyncio
import json
from hashlib import sha256
from urllib.parse import quote

from fastapi import HTTPException
from pydantic import BaseModel

from phileas_hoard.errors import PhileasError
from phileas_hoard.travel.hubcalls import unwrap

from .purchases import services


class Expense(BaseModel):
    shipment: str
    amount: str = ""
    account: str = ""
    category: str = ""


TOOL = {
    "name": "shipment_expense_save",
    "description": "Record or recover a shipment's expense in the ledger and return its family address.",
    "inputSchema": Expense.model_json_schema(),
    "annotations": {"readOnlyHint": False, "idempotentHint": True},
}


def lookup(modules, shipment):
    svc = services(modules, "shipments")
    try:
        row = svc.store.shipment(shipment)
    except PhileasError as exc:
        raise HTTPException(404, detail="shipment_not_found") from exc
    return svc, row


async def save(modules, args, lock):
    async with lock:
        svc, row = lookup(modules, args.shipment)
        existing = (row.get("extra") or {}).get("expense_uri")
        if existing:
            return {"uri": existing, "created": False}
        tag = "shipment-" + sha256(args.shipment.encode()).hexdigest()[:26]
        call = svc._hub_call

        async def ledger(tool, arguments):
            data, _ = unwrap(await asyncio.to_thread(call, "ledger", tool, arguments))
            if data is None:
                raise HTTPException(503, detail="ledger_unavailable")
            return data

        found = await ledger("list_entries", {"tag": tag, "limit": 1})
        items = found.get("items") or []
        if items:
            entry = items[0]
        else:
            amount = args.amount.strip()
            if not amount:
                raise HTTPException(422, detail="expense_amount_required")
            payload = {"kind": "expense", "amount": amount, "tags": [tag],
                       "counterparty": (row.get("merchant") or "")[:200],
                       "note": (row.get("item") or row.get("label") or "")[:2000]}
            if args.account.strip():
                payload["account"] = args.account.strip()
            if args.category.strip():
                payload["category"] = args.category.strip()
            stored = await ledger("add_entry", payload)
            entry = stored.get("entry") or {}
        if not entry.get("id"):
            raise HTTPException(503, detail="ledger_unavailable")
        uri = "hoard://ledger/tx/" + quote(str(entry["id"]), safe="")
        if modules["shipments"].app is not None and not modules["shipments"].stopping:
            current, _ = lookup(modules, args.shipment)
            current.store.db.execute("UPDATE shipments SET extra = json_set(extra, '$.expense_uri', json(?)) WHERE id = ?",
                                     (json.dumps(uri), args.shipment))
        return {"uri": uri, "created": not items}


def install(app, modules, lock):
    @app.get("/api/shipments/{shipment}/expense")
    async def get(shipment: str):
        _, row = lookup(modules, shipment)
        return {"uri": (row.get("extra") or {}).get("expense_uri")}

    @app.post("/api/shipment-expenses")
    async def create(args: Expense):
        return await save(modules, args, lock)
