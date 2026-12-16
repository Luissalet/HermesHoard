import pytest
from fastapi.testclient import TestClient

from hermes_hoard.app import create_app


@pytest.mark.parametrize(("destination", "operation", "endpoint"), [
    ("homehoard", "receive_delivery_lines", "inventory"),
    ("ledger", "reconcile_purchase", "ledger"),
])
def test_receipt_handoff_recovers_the_destination_after_a_lost_reply(tmp_path, monkeypatch, destination, operation, endpoint):
    monkeypatch.setenv("PHILEAS_OFFLINE", "1")
    monkeypatch.setenv("HOARD_EVENTS", "0")
    app = create_app(tmp_path, port=5221)
    with TestClient(app, base_url="http://localhost:5221") as client:
        client.put("/api/modules/shipments", json={"enabled": True}).raise_for_status()
        svc = app.state.modules["shipments"].app.state.services
        item = {"uri": "hoard://cookhoard/item/sample", "locator": "line:a", "revision": "4"}
        order = {"v": 1, "request_id": "order", "flow_id": "flow", "origin": item, "scope": {"sphere": "personal"},
                 "project": {"uri": "hoard://atlas/project/sample", "revision": "1"},
                 "payload": {"order_ref": "QA order", "currency": "EUR",
                             "lines": [{"line_id": "a", "item": item, "quantity": 3.5, "unit": "kg"}]}}
        source = client.post("/api/shipment-purchase-lines", json=order).json()["result"]
        shipment = source["uri"].rsplit("/", 1)[-1]
        registered = client.post("/api/shipment-purchase-receipts", json={
            "shipment": shipment, "request_id": "parcel", "lines": [{"line_id": "a", "quantity": 1.25}],
        }).json()
        target = {"uri": f"hoard://{destination}/record/sample", "revision": "2"}
        confirmed = {**target, "locator": "piece:7", "revision": "3"}
        writes = []
        remote = {}

        def receiver(app, tool, args):
            assert app == destination
            ident = args["request_id"]
            if tool == "family_delivery_get":
                return {"ok": True, "result": remote[ident]}
            assert tool == operation
            writes.append(args)
            remote[ident] = {"status": "done", "request_id": ident, "result": confirmed, "outputs": [], "details": {}}
            return {"ok": False}

        monkeypatch.setattr(svc, "_hub_call", receiver)
        endpoint = "/api/shipment-delivery-" + endpoint
        args = {"shipment": shipment, "receipt": "parcel"}
        args.update({"movement": target, "payments": {"a": 250}} if destination == "ledger" else {"place": target})
        assert client.post(endpoint, json=args).json()["retryable"]
        result = client.post(endpoint, json=args).json()
        assert result["result"] == confirmed
        assert client.post(endpoint, json=args).json() == result
        [sent] = writes
        assert sent["origin"] == registered["result"] and sent["project"] == order["project"]
        [line] = sent["payload"]["lines"]
        assert line["item"] == item and line["unit"] == "kg"
        if destination == "ledger":
            assert (line["received"], line["paid_minor"]) == (1.25, 250)
        else:
            assert line["quantity"] == 1.25 and sent["payload"]["shipment"] == registered["result"]
        data = client.get("/api/shipment-purchase-lines", params={"shipment": shipment}).json()["order"]
        assert data["receipts"][0]["handoffs"][result["request_id"]]["result"] == confirmed


def test_a_refused_payment_can_be_sent_again_with_other_amounts(tmp_path, monkeypatch):
    monkeypatch.setenv("PHILEAS_OFFLINE", "1")
    monkeypatch.setenv("HOARD_EVENTS", "0")
    app = create_app(tmp_path, port=5221)
    with TestClient(app, base_url="http://localhost:5221") as client:
        client.put("/api/modules/shipments", json={"enabled": True}).raise_for_status()
        svc = app.state.modules["shipments"].app.state.services
        item = {"uri": "hoard://cookhoard/item/sample", "revision": "4"}
        order = {"v": 1, "request_id": "order", "flow_id": "flow", "origin": item, "scope": {"sphere": "personal"},
                 "project": {"uri": "hoard://atlas/project/sample", "revision": "1"},
                 "payload": {"order_ref": "QA order", "currency": "EUR",
                             "lines": [{"line_id": "a", "item": item, "quantity": 3, "unit": "kg"}]}}
        shipment = client.post("/api/shipment-purchase-lines", json=order).json()["result"]["uri"].rsplit("/", 1)[-1]
        client.post("/api/shipment-purchase-receipts", json={
            "shipment": shipment, "request_id": "parcel", "lines": [{"line_id": "a", "quantity": 2}]}).raise_for_status()
        target = {"uri": "hoard://ledger/tx/sample", "revision": "2"}
        sent = []

        def receiver(app, tool, args):
            ident = args["request_id"]
            if tool == "family_delivery_get":
                return {"ok": True, "result": {"status": "missing", "request_id": ident}}
            paid = args["payload"]["lines"][0]["paid_minor"]
            sent.append(paid)
            if paid > 500:
                return {"ok": True, "result": {"status": "failed", "request_id": ident,
                                               "code": "amount_exceeds_movement", "retryable": False}}
            return {"ok": True, "result": {"status": "done", "request_id": ident, "result": target, "outputs": [], "details": {}}}

        monkeypatch.setattr(svc, "_hub_call", receiver)
        args = {"shipment": shipment, "receipt": "parcel", "movement": target, "payments": {"a": 900}}
        assert client.post("/api/shipment-delivery-ledger", json=args).json()["code"] == "amount_exceeds_movement"
        corrected = client.post("/api/shipment-delivery-ledger", json={**args, "payments": {"a": 400}}).json()
        assert corrected["status"] == "done"
        assert client.post("/api/shipment-delivery-ledger", json={**args, "payments": {"a": 400}}).json() == corrected
        assert sent == [900, 400]


def test_a_delivery_keeps_its_day_and_the_names_of_its_lines(tmp_path, monkeypatch):
    monkeypatch.setenv("PHILEAS_OFFLINE", "1")
    monkeypatch.setenv("HOARD_EVENTS", "0")
    app = create_app(tmp_path, port=5221)
    with TestClient(app, base_url="http://localhost:5221") as client:
        client.put("/api/modules/shipments", json={"enabled": True}).raise_for_status()
        svc = app.state.modules["shipments"].app.state.services
        item = {"uri": "hoard://cookhoard/menu-purchase/sample", "locator": "line:a", "revision": "4"}
        order = {"v": 1, "request_id": "order", "flow_id": "flow", "origin": item, "scope": {"sphere": "personal"},
                 "project": {"uri": "hoard://atlas/project/sample", "revision": "1"},
                 "payload": {"order_ref": "QA order", "currency": "EUR",
                             "lines": [{"line_id": "a", "title": "Example tape", "item": item, "quantity": 3, "unit": "ud"}]}}
        shipment = client.post("/api/shipment-purchase-lines", json=order).json()["result"]["uri"].rsplit("/", 1)[-1]
        first = {"shipment": shipment, "request_id": "parcel", "received_on": "2026-01-15", "lines": [{"line_id": "a", "quantity": 2}]}
        receipt = client.post("/api/shipment-purchase-receipts", json=first).json()["details"]["receipt"]
        assert receipt["received_at"].startswith("2026-01-15T12:00:00") and receipt["lines"][0]["title"] == "Example tape"
        assert client.post("/api/shipment-purchase-receipts", json={**first, "request_id": "late", "received_on": "2999-01-01"}).status_code == 422
        sent = []

        def receiver(app, tool, args):
            sent.append(args)
            return {"ok": True, "result": {"status": "done", "request_id": args["request_id"], "result": item, "outputs": [], "details": {}}}

        monkeypatch.setattr(svc, "_hub_call", receiver)
        place = {"uri": "hoard://homehoard/container/box", "revision": "1"}
        client.post("/api/shipment-delivery-inventory", json={"shipment": shipment, "receipt": "parcel", "place": place}).raise_for_status()
        assert sent[0]["payload"]["lines"][0]["label"] == "Example tape"
        assert sent[0]["payload"]["received_at"] == receipt["received_at"]
