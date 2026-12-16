"""Versioned requests and durable receipts for family writes."""

import asyncio
import json
from hashlib import sha256
from typing import Generic, Literal, TypeVar
from urllib.parse import unquote

from pydantic import BaseModel, ValidationError

from phileas_hoard.travel.hubcalls import unwrap

from .purchases import shipment_address


class Ref(BaseModel):
    uri: str
    revision: str
    locator: str | None = None


class Scope(BaseModel):
    sphere: str
    project: str | None = None
    world: str | None = None


Payload = TypeVar("Payload")


class Envelope(BaseModel, Generic[Payload]):
    v: Literal[1]
    request_id: str
    flow_id: str
    origin: Ref
    scope: Scope
    project: Ref
    payload: Payload


class DeliveryQuery(BaseModel):
    request_id: str


class TargetRef(Ref):
    revision: str = ""


def key(value):
    return sha256(json.dumps(value, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


def reference(shipment, locator):
    return {"uri": shipment_address(shipment["id"])["uri"], "locator": locator, "revision": str(shipment["updated_ts"])}


def shipment_id(ref):
    for prefix in ("hoard://hermes/shipment/", "hoard://phileas/shipment/"):
        if ref.uri.startswith(prefix):
            return unquote(ref.uri[len(prefix):])
    return ""


def done(request_id, result, **details):
    return {"status": "done", "request_id": request_id, "result": result, "outputs": [], "details": details}


def failed(request_id, code, retryable=False):
    return {"status": "failed", "request_id": request_id, "code": code, "retryable": retryable}


def stored(db, request_id):
    return db.one("SELECT fingerprint, response FROM family_deliveries WHERE request_id = ?", (request_id,))


def status(db, request_id):
    row = stored(db, request_id)
    return json.loads(row["response"]) if row else {"status": "missing", "request_id": request_id}


def once(db, operation, args, write):
    fingerprint = key([operation, args.model_dump(mode="json", exclude_none=True)])
    with db.transaction():
        existing = stored(db, args.request_id)
        if existing:
            if existing["fingerprint"] != fingerprint:
                return failed(args.request_id, "request_mismatch")
            return json.loads(existing["response"])
        response = write()
        if response["status"] == "done":
            db.execute("INSERT INTO family_deliveries VALUES (?, ?, ?)",
                       (args.request_id, fingerprint, json.dumps(response, ensure_ascii=False)))
        return response


async def resolve(target, scope):
    if target.revision:
        return target.model_dump(exclude_none=True)
    from .family_intake import fam_know
    answer = await asyncio.to_thread(fam_know.get, target.uri, scope=scope, timeout_s=4)
    for entry in (answer.get("result") or {}).get("items", []):
        if entry.get("uri") == target.uri and entry.get("revision"):
            return {"uri": target.uri, "revision": str(entry["revision"]),
                    **({"locator": target.locator or entry["locator"]} if target.locator or entry.get("locator") else {})}
    return None


def rejected(response):
    """The destination refused the request and wrote nothing, so the same transfer can be sent again with other data."""
    return response.get("status") == "failed" and not response.get("retryable")


def forget(db, request_id):
    with db.transaction():
        db.execute("DELETE FROM family_outbox WHERE request_id = ?", (request_id,))
        db.execute("DELETE FROM family_deliveries WHERE request_id = ?", (request_id,))


def outgoing_request_id(operation, identity):
    return "hermes-" + key([operation, identity])


def outgoing(operation, origin, context, payload, identity=None):
    request_id = outgoing_request_id(operation, identity if identity is not None else [origin, context, payload])
    return {"v": 1, "request_id": request_id, "origin": origin, "payload": payload, **context}


async def deliver(svc, app, operation, args, save):
    request_id = args["request_id"]
    db = svc.store.db
    previous = status(db, request_id)
    if previous["status"] == "done":
        return previous
    outbox = db.one("SELECT arguments FROM family_outbox WHERE request_id = ?", (request_id,))
    if outbox:
        args = json.loads(outbox["arguments"])
        response, _ = unwrap(await asyncio.to_thread(svc._hub_call, app, "family_delivery_get", {"request_id": request_id}))
    else:
        db.execute("INSERT INTO family_outbox VALUES (?, ?)", (request_id, json.dumps(args, ensure_ascii=False)))
        response = {"status": "missing", "request_id": request_id}
    if response and response.get("status") == "missing" and response.get("request_id") == request_id:
        response, _ = unwrap(await asyncio.to_thread(svc._hub_call, app, operation, args))
    if not response or response.get("request_id") != request_id:
        return failed(request_id, "destination_unavailable", retryable=True)
    if response.get("status") == "done":
        try:
            Ref.model_validate(response.get("result"))
        except ValidationError:
            return failed(request_id, "missing_destination_reference", retryable=True)
    if response.get("status") in ("pending", "done", "failed"):
        with db.transaction():
            if response["status"] == "done":
                save(response)
            db.execute("INSERT OR REPLACE INTO family_deliveries VALUES (?, ?, ?)",
                       (request_id, key([operation, args]), json.dumps(response, ensure_ascii=False)))
    return response


def tool(name, description, schema, read_only=False):
    return {"name": name, "description": description, "inputSchema": schema.model_json_schema(),
            "annotations": {"readOnlyHint": read_only, "idempotentHint": True}}
