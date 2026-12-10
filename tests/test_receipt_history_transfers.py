from fastapi.testclient import TestClient

from hermes_hoard.app import create_app


def test_history_opens_confirmed_reference_and_recovers_a_pending_transfer(tmp_path, monkeypatch):
    monkeypatch.setenv("PHILEAS_OFFLINE", "1")
    monkeypatch.setenv("HOARD_EVENTS", "0")
    app = create_app(tmp_path, port=5221)
    with TestClient(app, base_url="http://localhost:5221") as client:
        client.put("/api/modules/shipments", json={"enabled": True}).raise_for_status()
        svc = app.state.modules["shipments"].app.state.services
        item = {"uri": "hoard://cookhoard/item/sample", "revision": "1"}
        order = {"v": 1, "request_id": "qa-order", "flow_id": "qa-flow", "origin": item,
                 "scope": {"sphere": "personal"}, "project": {"uri": "hoard://atlas/project/sample", "revision": "1"},
                 "payload": {"order_ref": "QA order", "currency": "EUR",
                             "lines": [{"line_id": "qa", "item": item, "quantity": 3, "unit": "kg"}]}}
        shipment = client.post("/api/shipment-purchase-lines", json=order).json()["result"]["uri"].rsplit("/", 1)[-1]
        args = {"shipment": shipment, "request_id": "qa-receipt", "lines": [{"line_id": "qa", "quantity": 2}]}
        assert client.post("/api/shipment-purchase-receipts", json=args).json()["status"] == "done"
        place = {"uri": "hoard://homehoard/place/sample", "revision": "1"}
        inventory = {"uri": "hoard://homehoard/item/sample", "locator": "cell:1", "revision": "2"}
        movement = {"uri": "hoard://ledger/tx/sample", "locator": "row:2", "revision": "4"}

        def receiver(app, tool, args):
            ident = args["request_id"]
            if tool == "reconcile_purchase":
                return {"ok": True, "result": {"request_id": ident, "status": "pending", "job_id": "qa-job"}}
            return {"ok": True, "result": {"request_id": ident, "status": "done",
                                           "result": inventory if app == "homehoard" else movement}}

        monkeypatch.setattr(svc, "_hub_call", receiver)
        body = {"shipment": shipment, "receipt": "qa-receipt"}
        client.post("/api/shipment-delivery-inventory", json={**body, "place": place}).raise_for_status()
        pending = client.post("/api/shipment-delivery-ledger", json={**body, "movement": movement, "payments": {"qa": 200}}).json()
        history = "/api/receipts/history"
        [receipt] = client.get(history).json()["items"]
        assert [(row["status"], row["result"]) for row in receipt["transfers"]] == [("pending", None), ("done", inventory)]
        client.post("/api/shipment-transfers", json={"shipment": shipment, "request_id": pending["request_id"]}).raise_for_status()
        [receipt] = client.get(history).json()["items"]
        assert [row["result"] for row in receipt["transfers"]] == [movement, inventory]
