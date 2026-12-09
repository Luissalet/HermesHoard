"""Send a parcel's pickup deadline to the family's deadline tracker."""
import asyncio
import json
from urllib.parse import quote

from fastapi import HTTPException
from pydantic import BaseModel

from phileas_hoard.travel.hubcalls import unwrap

from .expenses import lookup
from .purchases import shipment_address


class PickupDeadline(BaseModel):
    shipment: str


TOOL = {
    "name": "shipment_pickup_deadline_save",
    "description": "Create or update a parcel pickup deadline in the family and return its address.",
    "inputSchema": PickupDeadline.model_json_schema(),
    "annotations": {"readOnlyHint": False, "idempotentHint": True},
}


async def save(modules, shipment, lock):
    async with lock:
        svc, row = lookup(modules, shipment)
        due = (row["pickup_deadline"] or "")[:10]
        if not due:
            raise HTTPException(422, detail="missing_pickup_deadline")
        source = shipment_address(row["id"])["uri"]
        extra = (row.get("extra") or {}).get("pickup_deadline_ref") or {}
        title = "Collect parcel" if svc.setting("ui.language") == "en" else "Recoger paquete"
        label = row["label"] or row["item"] or row["merchant"]
        if label:
            title += " - " + label
        arguments = {
            "title": title[:160], "due": due, "kind": "custom", "source": "hermes",
            "source_ref": source, "external_key": "pickup:" + row["id"],
        }
        receipt, _ = unwrap(await asyncio.to_thread(svc._hub_call, "kafka", "deadline_add", arguments))
        if not receipt or not receipt.get("deadline_id"):
            raise HTTPException(503, detail="deadlines_unavailable")
        result = {"uri": "hoard://kafka/deadline/" + quote(str(receipt["deadline_id"]), safe=""), "date": due}
        module = modules["shipments"]
        if module.app is not None and not module.stopping:
            current, _ = lookup(modules, shipment)
            if result != extra:
                current.store.db.execute(
                    "UPDATE shipments SET extra = json_set(extra, '$.pickup_deadline_ref', json(?)) WHERE id = ?",
                    (json.dumps(result), shipment),
                )
        return result


def install(app, modules, lock):
    @app.post("/api/shipment-pickup-deadlines")
    async def create(args: PickupDeadline):
        return await save(modules, args.shipment, lock)
