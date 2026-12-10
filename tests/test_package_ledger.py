from fastapi.testclient import TestClient

from hermes_hoard.app import create_app


def test_package_receipt_exposes_confirmed_ledger_movement_with_locator(tmp_path, monkeypatch):
    monkeypatch.setenv("PHILEAS_OFFLINE", "1")
    monkeypatch.setenv("HOARD_EVENTS", "0")
    app = create_app(tmp_path, port=5221)
    with TestClient(app, base_url="http://localhost:5221") as client:
        client.put("/api/modules/shipments", json={"enabled": True}).raise_for_status()
        svc = app.state.modules["shipments"].app.state.services
        package = svc.store.create_shipment(label="QA package")["id"]
        item = {"uri": "hoard://cookhoard/item/sample", "revision": "1"}
        order = {"v": 1, "request_id": "qa-order", "flow_id": "qa-flow", "origin": item,
                 "scope": {"sphere": "personal"}, "project": {"uri": "hoard://atlas/project/sample", "revision": "1"},
                 "payload": {"order_ref": "QA order", "currency": "JPY",
                             "lines": [{"line_id": "qa-oats", "item": item, "quantity": 3, "unit": "kg"}]}}
        shipment = client.post("/api/shipment-purchase-lines", json=order).json()["result"]["uri"].rsplit("/", 1)[-1]
        client.post("/api/shipment-package-plans/receive", json={
            "shipment": shipment, "package": package, "request_id": "qa-first", "lines": [{"line_id": "qa-oats", "quantity": 1.25}],
        }).raise_for_status()
        movement = {"uri": "hoard://ledger/tx/sample", "locator": "entry:portion", "revision": "3"}
        writes = []

        def receiver(app, tool, args):
            assert (app, tool) == ("ledger", "reconcile_purchase")
            writes.append(args)
            return {"ok": True, "result": {"request_id": args["request_id"], "status": "done",
                                           "result": movement, "details": {"matched_minor": 250, "remaining_minor": 50}}}

        monkeypatch.setattr(svc, "_hub_call", receiver)
        reply = client.post("/api/shipment-delivery-ledger", json={
            "shipment": shipment, "receipt": "qa-first", "movement": movement, "payments": {"qa-oats": 250},
        }).raise_for_status().json()
        [sent] = writes
        assert sent["payload"]["currency"] == "JPY"
        assert sent["payload"]["lines"][0]["paid_minor"] == 250 and sent["payload"]["lines"][0]["received"] == 1.25
        [receipt] = client.get("/api/shipment-receipt-packages", params={"shipment": package}).json()["items"]
        assert receipt["currency"] == "JPY" and receipt["receipt"] == "qa-first"
        assert receipt["ledger"][reply["request_id"]]["result"] == movement
